"""An application over two addons: it merges their schemas and renames, and the
queries of the addons follow."""

import typing as t

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import SqliteProject, SqliteSqlUnit
from ingot_sql.project import SqlProject
from ingot_sql.sql import BoundStatement, SqlUnit
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import (
    BoundSqlColumn,
    SqlColumn,
    SqlForeignKey,
    SqlSchemaUnit,
    SqlShardedTable,
    SqlSpace,
    SqlTable,
    sql_foreign_key,
)


# an addon of profiles and sessions
class AuthProfilesTable(SqlTable):
    tbl_name = "auth_profiles"
    uid = SqlColumn("uid")
    name = SqlColumn("name")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)


class AuthSessionsTable(SqlTable):
    tbl_name = "auth_sessions"
    uid = SqlColumn("uid")
    profile_uid = SqlColumn("profile_uid")

    @sql_foreign_key
    def fk_profile(self) -> SqlForeignKey[AuthProfilesTable]:
        return SqlForeignKey(AuthProfilesTable, self.profile_uid)


class AuthActivitiesTable(SqlShardedTable):
    tbl_name = "auth_activities"


class AuthSpace(SqlSpace):
    profiles = AuthProfilesTable()
    sessions = AuthSessionsTable()
    activities = AuthActivitiesTable()


class AuthSqlSchemaUnit(SqlSchemaUnit):
    auth = Slot(AuthSpace)


class AuthSqlUnit(SqlUnit):
    schema = Slot(AuthSqlSchemaUnit)


class AuthProject(SqlProject):
    sql = Slot(AuthSqlUnit)


# an addon of a shop
class ShopOrdersTable(SqlTable):
    tbl_name = "shop_orders"


class ShopSpace(SqlSpace):
    orders = ShopOrdersTable()


class ShopSqlSchemaUnit(SqlSchemaUnit):
    shop = Slot(ShopSpace)


# the application: both addons, a table and a column renamed, a column added
class AppProfilesTable(AuthProfilesTable):
    tbl_name = "users"
    name = SqlColumn("login")
    locale = SqlColumn("locale")


class AppAuthSpace(AuthSpace):
    profiles = AppProfilesTable()


class AppSqlSchemaUnit(AuthSqlSchemaUnit, ShopSqlSchemaUnit):
    auth = Slot(AppAuthSpace)


class AppSqlUnit(AuthSqlUnit, SqliteSqlUnit):
    schema = Slot(AppSqlSchemaUnit)


class AppProject(AuthProject, SqliteProject):
    sql = Slot(AppSqlUnit)


def join[DialectType, TableType: SqlTable](
    queries: BaseSqlQueriesUnit[DialectType],
    column: BoundSqlColumn,
    fk: SqlForeignKey[TableType],
    joined: TableType,
) -> BoundStatement[DialectType]:
    """A method of an addon relating two tables."""
    quote = queries.quote_name
    (own,), (pk,) = fk.get_columns(), joined.get_pk()
    table = own.get_table()
    return BoundStatement(
        text=f"SELECT {quote(joined)}.{quote(column)} FROM {quote(table)}"
        f" JOIN {quote(joined)} ON {quote(table)}.{quote(own)}"
        f" = {quote(joined)}.{quote(pk)}"
    )


class ApplicationTestCase(ProjectTestCase):
    app = ProjectFixture(AppProject)

    async def test_an_application_merges_the_spaces_of_its_addons(self) -> None:
        spaces = self.app.sql.schema
        self.assertIsInstance(spaces.auth, AppAuthSpace)
        self.assertIsInstance(spaces.shop, ShopSpace)

    async def test_the_queries_of_an_addon_follow_a_renaming(self) -> None:
        db = await self.app.sql.databases.default
        # as the addon reads it, its tables those of the application
        project: AuthProject = self.app
        space = project.sql.schema.auth
        async with db.transaction() as tx:
            for text in (
                "CREATE TABLE users (uid TEXT, login TEXT, locale TEXT)",
                "CREATE TABLE auth_sessions (uid TEXT, profile_uid TEXT)",
                "INSERT INTO users VALUES ('1', 'bee', 'en'), ('2', 'al', 'en')",
                "INSERT INTO auth_sessions VALUES ('s', '1')",
            ):
                await tx.execute(BoundStatement(text=text))
            names = join(
                db.queries,
                space.profiles.name,
                space.sessions.fk_profile(),
                space.profiles,
            )
            async with tx.fetch_all(names) as rows:
                self.assertEqual([row async for row in rows], [("bee",)])


# What mypy takes and refuses, checked by `make lint`: never called. Each
# `type: ignore` is a line that must be an error, else mypy reports the ignore
# unused. Inside the function: the wrong space would not be made at run time.
def check_types(
    project: AuthProject, app: AppProject, queries: BaseSqlQueriesUnit[str]
) -> None:
    space = project.sql.schema.auth
    profiles, sessions = space.profiles, space.sessions
    orders = app.sql.schema.shop.orders
    t.assert_type(profiles.uid, BoundSqlColumn)
    t.assert_type(sessions.fk_profile(), SqlForeignKey[AuthProfilesTable])
    t.assert_type(app.sql.schema.auth.profiles.locale, BoundSqlColumn)

    # of no shard at run time alone: mypy takes it
    queries.quote_name(space.activities)
    t.assert_type(space.activities.get_shard("1"), AuthActivitiesTable)
    profiles.get_shard("1")  # type: ignore[attr-defined]

    class OwnShards(AuthActivitiesTable):
        @t.override  # type: ignore[misc]
        def get_shard(self, key: str) -> t.Self:
            return self

    class WrongSpace(AuthSpace):
        profiles = ShopOrdersTable()  # type: ignore[assignment]

    class WrongReference(AuthSessionsTable):
        @sql_foreign_key
        @t.override
        def fk_profile(  # type: ignore[override]
            self,
        ) -> SqlForeignKey[ShopOrdersTable]:
            return SqlForeignKey(ShopOrdersTable, self.profile_uid)

    fk = sessions.fk_profile()
    join(queries, profiles.name, fk, orders)  # type: ignore[misc]
    join(queries, profiles.name, sessions.uid, profiles)  # type: ignore[arg-type]

    profiles.name = profiles.uid  # type: ignore[assignment]
    queries.quote_name(AuthProfilesTable.uid)  # type: ignore[arg-type]
    queries.quote_name(profiles.locale)  # type: ignore[attr-defined]
    queries.quote_name(space)  # type: ignore[arg-type]
