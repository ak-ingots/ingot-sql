"""
The schema: the names of tables and columns in code, as two addons declare
theirs and an application merges, renames and extends them.
"""

import dataclasses
import pickle
import typing as t
import unittest

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql import sql as ingot_sql_sql
from ingot_sql.contrib.aiosqlite import (
    SqliteProject,
    SqliteQueriesUnit,
    SqliteSqlUnit,
)
from ingot_sql.project import SqlProject
from ingot_sql.sql import (
    BoundStatement,
    SqlStatementError,
    SqlUnit,
    schema,
)
from ingot_sql.sql.queries import BaseSqlQueriesUnit
from ingot_sql.sql.schema import (
    BaseSqlName,
    BoundSqlColumn,
    SqlColumn,
    SqlForeignKey,
    SqlSchemaUnit,
    SqlShardedTable,
    SqlSpace,
    SqlTable,
    sql_foreign_key,
)

from .dialects import DialectsProject, Name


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

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)

    @sql_foreign_key
    def fk_profile(self) -> SqlForeignKey[AuthProfilesTable]:
        return SqlForeignKey(AuthProfilesTable, self.profile_uid)


class AuthActivitiesTable(SqlShardedTable):
    # a table a month
    tbl_name = "auth_activities"
    uid = SqlColumn("uid")
    who = SqlColumn("who")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)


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
    uid = SqlColumn("uid")
    # a table of another space: no reference
    profile_uid = SqlColumn("profile_uid")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)


class ShopCategoriesTable(SqlTable):
    tbl_name = "shop_categories"
    uid = SqlColumn("uid")
    parent_uid = SqlColumn("parent_uid")
    title = SqlColumn("title")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)

    @sql_foreign_key
    def fk_parent(self) -> "SqlForeignKey[ShopCategoriesTable]":
        return SqlForeignKey(ShopCategoriesTable, self.parent_uid)


class ShopLinesTable(SqlTable):
    """A key of two columns."""

    tbl_name = "shop_lines"
    order_uid = SqlColumn("order_uid")
    position = SqlColumn("position")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.order_uid, self.position)


class ShopReturnsTable(SqlTable):
    """A reference of two columns."""

    tbl_name = "shop_returns"
    order_uid = SqlColumn("order_uid")
    position = SqlColumn("position")

    @sql_foreign_key
    def fk_line(self) -> SqlForeignKey[ShopLinesTable]:
        return SqlForeignKey(ShopLinesTable, self.order_uid, self.position)


class ShopSpace(SqlSpace):
    orders = ShopOrdersTable()
    categories = ShopCategoriesTable()
    lines = ShopLinesTable()
    returns = ShopReturnsTable()


class ShopSqlSchemaUnit(SqlSchemaUnit):
    shop = Slot(ShopSpace)


class ShopSqlUnit(SqlUnit):
    schema = Slot(ShopSqlSchemaUnit)


class ShopProject(SqlProject):
    sql = Slot(ShopSqlUnit)


# the addon of profiles alone, on SQLite
class AuthSqliteUnit(AuthSqlUnit, SqliteSqlUnit):
    pass


class AuthSqliteProject(AuthProject, SqliteProject):
    sql = Slot(AuthSqliteUnit)


# the application: both addons, a table and a column renamed, a column added
class AppProfilesTable(AuthProfilesTable):
    tbl_name = "users"
    name = SqlColumn("login")
    locale = SqlColumn("locale")


class AppActivitiesTable(AuthActivitiesTable):
    tbl_name = "log"
    trace = SqlColumn("trace")


class AppAuthSpace(AuthSpace):
    profiles = AppProfilesTable()
    activities = AppActivitiesTable()


class AppSqlSchemaUnit(AuthSqlSchemaUnit, ShopSqlSchemaUnit):
    auth = Slot(AppAuthSpace)


class AppSqlUnit(AuthSqlUnit, ShopSqlUnit, SqliteSqlUnit):
    schema = Slot(AppSqlSchemaUnit)


class AppProject(AuthProject, ShopProject, SqliteProject):
    sql = Slot(AppSqlUnit)


def find_name[DialectType](
    queries: BaseSqlQueriesUnit[DialectType], project: AuthProject, uid: str
) -> BoundStatement[DialectType]:
    profiles = project.sql.schema.auth.profiles
    quote, marks = queries.quote_name, queries.generate_placeholders()
    return BoundStatement(
        text=(
            f"SELECT {quote(profiles.name)} FROM {quote(profiles)}"
            f" WHERE {quote(profiles.uid)} = {next(marks)}"
        ),
        values=(uid,),
    )


def join_names[DialectType, TableType: SqlTable](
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
        text=(
            f"SELECT {quote(joined)}.{quote(column)} FROM {quote(table)}"
            f" JOIN {quote(joined)} ON {quote(table)}.{quote(own)}"
            f" = {quote(joined)}.{quote(pk)}"
        )
    )


def list_parents[DialectType, TableType: SqlTable](
    queries: BaseSqlQueriesUnit[DialectType],
    column: BoundSqlColumn,
    fk: SqlForeignKey[TableType],
    table: TableType,
) -> BoundStatement[DialectType]:
    """A method of an addon joining a table with itself."""
    quote = queries.quote_name
    (own,), (pk,) = fk.get_columns(), table.get_pk()
    return BoundStatement(
        text=(
            f"SELECT p.{quote(column)} FROM {quote(table)} AS c"
            f" JOIN {quote(table)} AS p ON c.{quote(own)} = p.{quote(pk)}"
        )
    )


def list_actors[DialectType](
    queries: BaseSqlQueriesUnit[DialectType], project: AuthProject, month: str
) -> BoundStatement[DialectType]:
    activities = project.sql.schema.auth.activities.get_shard(month)
    quote = queries.quote_name
    return BoundStatement(
        text=f"SELECT {quote(activities.who)} FROM {quote(activities)}"
    )


async def fetch(
    project: SqlProject,
    query: BoundStatement[t.Any],
    *setup: BoundStatement[t.Any],
) -> list[tuple[t.Any, ...]]:
    db = await project.sql.databases.default
    async with db.transaction() as tx:
        for statement in setup:
            await tx.execute(statement)
        async with tx.fetch_all(query) as rows:
            return [row async for row in rows]


class ExportsTestCase(unittest.TestCase):
    def test_the_base_of_the_names_is_public_from_the_schema_alone(self) -> None:
        self.assertIn("BaseSqlName", schema.__all__)
        self.assertNotIn("BaseSqlName", ingot_sql_sql.__all__)
        self.assertNotIn("SqlName", ingot_sql_sql.__all__)

    def test_the_schema_is_public_from_its_package(self) -> None:
        for name in (
            "BoundSqlColumn",
            "SqlColumn",
            "SqlForeignKey",
            "SqlSchemaUnit",
            "SqlShardedTable",
            "SqlSpace",
            "SqlTable",
            "sql_foreign_key",
        ):
            with self.subTest(name):
                self.assertIn(name, schema.__all__)

    def test_the_unit_lives_in_the_init_of_its_package(self) -> None:
        self.assertEqual(SqlSchemaUnit.__module__, "ingot_sql.sql.schema")


class NamesTestCase(ProjectTestCase):
    dialects = ProjectFixture(DialectsProject)

    async def test_a_name_made_by_hand_a_table_and_a_bound_column_are_names(
        self,
    ) -> None:
        profiles = AuthProfilesTable()
        for name, expected in (
            (Name("a"), "a"),
            (profiles, "auth_profiles"),
            (profiles.name, "name"),
        ):
            with self.subTest(expected):
                self.assertIsInstance(name, BaseSqlName)
                self.assertEqual(name.get_name(), expected)

    async def test_a_base_name_gives_no_name(self) -> None:
        with self.assertRaises(NotImplementedError):
            BaseSqlName().get_name()

    async def test_a_bound_column_is_a_direct_subclass_of_the_base_name(self) -> None:
        self.assertEqual(BoundSqlColumn.__bases__, (BaseSqlName,))

    async def test_a_name_and_a_column_have_no_public_name(self) -> None:
        self.assertFalse(dataclasses.is_dataclass(BoundSqlColumn))
        self.assertFalse(hasattr(Name("a"), "name"))
        self.assertFalse(hasattr(AuthProfilesTable().uid, "name"))

    async def test_the_queries_unit_takes_the_names_of_the_schema(self) -> None:
        users = AuthProfilesTable()
        for name, text in ((users, '"auth_profiles"'), (users.name, '"name"')):
            with self.subTest(text):
                self.assertEqual(self.dialects.sqlite.quote_name(name), text)

    async def test_a_name_is_quoted_as_what_get_name_gives(self) -> None:
        class OwnName(BaseSqlName):
            @t.override
            def get_name(self) -> str:
                return 'a"b'

        self.assertEqual(self.dialects.sqlite.quote_name(OwnName()), '"a""b"')

    async def test_each_dialect_quotes_a_table_and_a_column_its_own_way(self) -> None:
        class Odd(SqlTable):
            tbl_name = 'a"`b'
            share = SqlColumn("10%")

        for queries, text in (
            (self.dialects.sqlite, '"10%" "a""`b"'),
            (self.dialects.psycopg, '"10%%" "a""`b"'),
            (self.dialects.connector, '`10%` `a"``b`'),
        ):
            with self.subTest(queries.name):
                quoted = (
                    f"{queries.quote_name(Odd().share)} {queries.quote_name(Odd())}"
                )
                self.assertEqual(quoted, text)

    async def test_a_nul_in_a_table_or_a_column_is_refused(self) -> None:
        class Nul(SqlTable):
            tbl_name = "a\0b"
            uid = SqlColumn("c\0d")

        for name in (Nul(), Nul().uid):
            with self.subTest(type(name).__name__):
                with self.assertRaises(SqlStatementError) as caught:
                    self.dialects.sqlite.quote_name(name)
                self.assertIs(caught.exception.sql, name)


class ColumnTestCase(unittest.TestCase):
    def test_a_column_on_its_class_is_the_declared_one_and_no_name(self) -> None:
        self.assertIsInstance(AuthProfilesTable.uid, SqlColumn)
        self.assertIs(AuthProfilesTable.uid, AuthProfilesTable.uid)
        self.assertNotIsInstance(AuthProfilesTable.uid, BaseSqlName)

    def test_a_column_on_a_table_is_read_only(self) -> None:
        profiles = AuthProfilesTable()
        with self.assertRaises(AttributeError):
            profiles.name = profiles.uid  # type: ignore[assignment]
        self.assertEqual(profiles.name.get_name(), "name")

    def test_a_column_on_a_table_is_bound_to_it(self) -> None:
        profiles = AuthProfilesTable()
        column = profiles.name
        self.assertIs(type(column), BoundSqlColumn)
        self.assertIs(column.get_table(), profiles)
        self.assertEqual(column.get_name(), "name")

    def test_a_column_is_bound_anew_and_equal_by_its_table_and_name(self) -> None:
        profiles = AuthProfilesTable()
        # both alive: a hash of the address would differ
        first, second = profiles.name, profiles.name
        self.assertIsNot(first, second)
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertEqual(len({first, second}), 1)
        self.assertNotEqual(profiles.name, profiles.uid)
        self.assertNotEqual(profiles.name, AuthProfilesTable().name)
        self.assertNotEqual(profiles.name, Name("name"))


class TableTestCase(unittest.TestCase):
    def test_the_columns_are_listed_bound_in_the_order_declared(self) -> None:
        class Ordered(SqlTable):
            tbl_name = "ordered"
            c = SqlColumn("c")
            a = SqlColumn("a")
            b = SqlColumn("b")

        table = Ordered()
        self.assertEqual(list(table.list_columns()), [table.c, table.a, table.b])

    def test_a_table_has_no_columns_key_nor_references_by_default(self) -> None:
        class Empty(SqlTable):
            tbl_name = "empty"

        table = Empty()
        self.assertEqual(list(table.list_columns()), [])
        self.assertEqual(table.get_pk(), ())
        self.assertEqual(list(table.list_foreign_keys()), [])

    def test_a_column_may_be_called_name_or_pk(self) -> None:
        class Named(SqlTable):
            tbl_name = "named"
            name = SqlColumn("name")
            pk = SqlColumn("pk")

        table = Named()
        self.assertEqual(table.get_name(), "named")
        self.assertEqual([c.get_name() for c in table.list_columns()], ["name", "pk"])

    def test_a_column_attribute_of_the_prefix_of_the_table_is_refused(self) -> None:
        with self.assertRaises(TypeError):

            class Prefixed(SqlTable):
                tbl_name = "prefixed"
                tbl_extra = SqlColumn("extra")

        with self.assertRaises(TypeError):

            class PrefixedLater(AuthProfilesTable):
                tbl_extra = SqlColumn("extra")

    def test_a_subclass_renames_and_adds_in_the_order_of_its_parent(self) -> None:
        profiles = AppProfilesTable()
        self.assertEqual(profiles.get_name(), "users")
        self.assertEqual(
            [c.get_name() for c in profiles.list_columns()],
            ["uid", "login", "locale"],
        )
        self.assertIs(profiles.uid.get_table(), profiles)
        self.assertEqual(profiles.get_pk(), (profiles.uid,))

    def test_a_subclass_leaves_its_parent_as_it_was(self) -> None:
        profiles = AuthProfilesTable()
        self.assertEqual(profiles.get_name(), "auth_profiles")
        self.assertEqual(
            [c.get_name() for c in profiles.list_columns()], ["uid", "name"]
        )


class KeyTestCase(unittest.TestCase):
    def test_a_key_of_several_columns_is_given_in_its_order(self) -> None:
        lines = ShopLinesTable()
        self.assertEqual(lines.get_pk(), (lines.order_uid, lines.position))

    def test_a_reference_gives_the_table_and_its_columns(self) -> None:
        returns = ShopReturnsTable()
        key = returns.fk_line()
        self.assertIs(key.get_references(), ShopLinesTable)
        self.assertEqual(key.get_columns(), (returns.order_uid, returns.position))
        self.assertEqual(
            [k.get_columns() for k in returns.list_foreign_keys()], [key.get_columns()]
        )

    def test_a_key_and_a_reference_follow_a_renamed_column(self) -> None:
        class Sessions(AuthSessionsTable):
            profile_uid = SqlColumn("user_uid")

        (column,) = Sessions().fk_profile().get_columns()
        self.assertEqual(column.get_name(), "user_uid")

        class Lines(ShopLinesTable):
            position = SqlColumn("line_no")

        self.assertEqual(
            [c.get_name() for c in Lines().get_pk()], ["order_uid", "line_no"]
        )

    def test_a_reference_declared_again_without_the_mark_keeps_it(self) -> None:
        class Sessions(AuthSessionsTable):
            @t.override
            def fk_profile(self) -> SqlForeignKey[AuthProfilesTable]:
                return SqlForeignKey(AuthProfilesTable, self.uid)

        (key,) = Sessions().list_foreign_keys()
        self.assertEqual(key.get_columns()[0].get_name(), "uid")


class ShardedTableTestCase(ProjectTestCase):
    dialects = ProjectFixture(DialectsProject)

    def test_a_shard_is_a_table_of_the_same_class_named_by_its_key(self) -> None:
        for activities, name in (
            (AuthActivitiesTable(), "auth_activities_202612"),
            (AppActivitiesTable(), "log_202612"),
        ):
            with self.subTest(name):
                shard = activities.get_shard("202612")
                self.assertIs(type(shard), type(activities))
                self.assertIsInstance(shard, SqlTable)
                self.assertEqual(shard.get_name(), name)

    def test_a_table_is_made_of_a_shard_by_its_key(self) -> None:
        self.assertEqual(AuthActivitiesTable("1").get_name(), "auth_activities_1")

    def test_a_shard_of_a_shard_is_named_by_its_key_alone(self) -> None:
        shard = AuthActivitiesTable().get_shard("1").get_shard("2")
        self.assertEqual(shard.get_name(), "auth_activities_2")

    def test_the_columns_of_a_shard_are_bound_to_it(self) -> None:
        shard = AppActivitiesTable().get_shard("1")
        self.assertIs(shard.who.get_table(), shard)
        self.assertEqual(shard.who, shard.who)
        self.assertEqual(shard.get_pk(), (shard.uid,))
        self.assertEqual(
            [c.get_name() for c in shard.list_columns()], ["uid", "who", "trace"]
        )

    def test_the_columns_of_two_shards_are_not_equal(self) -> None:
        activities = AuthActivitiesTable()
        for other in ("2", "1"):
            with self.subTest(other):
                self.assertNotEqual(
                    activities.get_shard("1").who, activities.get_shard(other).who
                )

    def test_a_table_of_no_shard_is_no_name(self) -> None:
        activities = AuthActivitiesTable()
        activities.get_shard("1")
        with self.assertRaises(SqlStatementError) as caught:
            activities.get_name()
        self.assertIn("auth_activities", str(caught.exception))
        self.assertIs(caught.exception.sql, activities)
        copy = pickle.loads(pickle.dumps(caught.exception))
        self.assertIs(type(copy), SqlStatementError)
        self.assertEqual(str(copy), str(caught.exception))

    async def test_a_queries_unit_refuses_a_table_of_no_shard(self) -> None:
        activities = AuthActivitiesTable()
        with self.assertRaises(SqlStatementError) as caught:
            self.dialects.sqlite.quote_name(activities)
        self.assertIs(caught.exception.sql, activities)

    async def test_the_key_of_a_shard_is_quoted_with_its_name(self) -> None:
        shard = AuthActivitiesTable().get_shard('a"b')
        self.assertEqual(
            self.dialects.sqlite.quote_name(shard), '"auth_activities_a""b"'
        )

    async def test_a_nul_in_the_key_of_a_shard_is_refused(self) -> None:
        shard = AuthActivitiesTable().get_shard("a\0b")
        with self.assertRaises(SqlStatementError) as caught:
            self.dialects.sqlite.quote_name(shard)
        self.assertIs(caught.exception.sql, shard)


class SpaceTestCase(unittest.TestCase):
    def test_a_reference_to_a_table_not_of_the_space_is_refused(self) -> None:
        with self.assertRaises(TypeError):

            class NoProfiles(SqlSpace):
                sessions = AuthSessionsTable()

    def test_a_reference_of_a_sharded_table_stays_in_the_space(self) -> None:
        class Visits(SqlShardedTable):
            tbl_name = "visits"
            profile_uid = SqlColumn("profile_uid")

            @sql_foreign_key
            def fk_profile(self) -> SqlForeignKey[AuthProfilesTable]:
                return SqlForeignKey(AuthProfilesTable, self.profile_uid)

        with self.assertRaises(TypeError):

            class NoProfiles(SqlSpace):
                visits = Visits()

    def test_a_reference_added_by_an_application_stays_in_the_space(self) -> None:
        class Orders(ShopOrdersTable):
            @sql_foreign_key
            def fk_buyer(self) -> SqlForeignKey[AuthProfilesTable]:
                return SqlForeignKey(AuthProfilesTable, self.profile_uid)

        with self.assertRaises(TypeError):

            class AppShopSpace(ShopSpace):
                orders = Orders()

    def test_a_one_to_one_reference_is_the_key_of_its_table(self) -> None:
        class Secrets(SqlTable):
            tbl_name = "secrets"
            profile_uid = SqlColumn("profile_uid")

            @t.override
            def get_pk(self) -> tuple[BoundSqlColumn, ...]:
                return (self.profile_uid,)

            @sql_foreign_key
            def fk_profile(self) -> SqlForeignKey[AuthProfilesTable]:
                return SqlForeignKey(AuthProfilesTable, self.profile_uid)

        class Space(SqlSpace):
            profiles = AuthProfilesTable()
            secrets = Secrets()

        secrets = Space.secrets
        self.assertEqual(secrets.fk_profile().get_columns(), secrets.get_pk())

    def test_a_reference_not_of_the_whole_key_is_refused(self) -> None:
        class Returns(SqlTable):
            tbl_name = "returns"
            order_uid = SqlColumn("order_uid")

            @sql_foreign_key
            def fk_line(self) -> SqlForeignKey[ShopLinesTable]:
                return SqlForeignKey(ShopLinesTable, self.order_uid)

        with self.assertRaises(TypeError):

            class Space(SqlSpace):
                lines = ShopLinesTable()
                returns = Returns()

    def test_a_reference_of_no_columns_is_refused(self) -> None:
        class Keyless(SqlTable):
            tbl_name = "keyless"

        class Pointing(SqlTable):
            tbl_name = "pointing"

            @sql_foreign_key
            def fk_keyless(self) -> SqlForeignKey[Keyless]:
                return SqlForeignKey(Keyless)

        with self.assertRaises(TypeError):

            class Space(SqlSpace):
                keyless = Keyless()
                pointing = Pointing()

    def test_a_reference_to_a_subclass_is_not_met_by_its_parent(self) -> None:
        class Sessions(SqlTable):
            tbl_name = "sessions"
            profile_uid = SqlColumn("profile_uid")

            @sql_foreign_key
            def fk_profile(self) -> SqlForeignKey[AppProfilesTable]:
                return SqlForeignKey(AppProfilesTable, self.profile_uid)

        with self.assertRaises(TypeError):

            class Space(SqlSpace):
                profiles = AuthProfilesTable()
                sessions = Sessions()

    def test_a_table_replaced_by_its_subclass_is_still_the_one_referred_to(
        self,
    ) -> None:
        class Space(SqlSpace):
            profiles = AppProfilesTable()
            sessions = AuthSessionsTable()

        self.assertIs(Space.sessions.fk_profile().get_references(), AuthProfilesTable)


class ProjectSchemaTestCase(ProjectTestCase):
    sqlite = ProjectFixture(SqliteProject)
    app = ProjectFixture(AppProject)

    async def test_the_sql_unit_has_the_schema_in_its_slot(self) -> None:
        self.assertIs(SqlUnit.schema.cls, SqlSchemaUnit)
        self.assertIsInstance(self.sqlite.sql.schema, SqlSchemaUnit)

    async def test_an_application_merges_the_spaces_of_its_addons(self) -> None:
        spaces = self.app.sql.schema
        self.assertIsInstance(spaces.auth, AppAuthSpace)
        self.assertIsInstance(spaces.shop, ShopSpace)
        self.assertEqual(spaces.auth.full_name, "sql.schema.auth")
        self.assertEqual(spaces.shop.orders.get_name(), "shop_orders")

    async def test_an_application_reads_the_column_it_added(self) -> None:
        profiles = self.app.sql.schema.auth.profiles
        queries = self.app.sql.databases.default.queries
        self.assertEqual(queries.quote_name(profiles.locale), '"locale"')
        self.assertEqual(queries.quote_name(profiles), '"users"')


class QueriesOfAnAddonTestCase(ProjectTestCase):
    auth = ProjectFixture(AuthSqliteProject)
    app = ProjectFixture(AppProject)

    async def test_the_queries_of_an_addon_take_the_names_of_its_tables(
        self,
    ) -> None:
        queries = self.auth.sql.databases.default.queries
        rows = await fetch(
            self.auth,
            find_name(queries, self.auth, "1"),
            BoundStatement(text="CREATE TABLE auth_profiles (uid TEXT, name TEXT)"),
            BoundStatement(
                text="INSERT INTO auth_profiles VALUES (?, ?)", values=("1", "bee")
            ),
        )
        self.assertEqual(rows, [("bee",)])

    async def test_the_queries_of_an_addon_follow_a_renaming(self) -> None:
        space = self.app.sql.schema.auth
        queries = self.app.sql.databases.default.queries
        create: tuple[BoundStatement[t.Any], ...] = (
            BoundStatement(
                text="CREATE TABLE users (uid TEXT, login TEXT, locale TEXT)"
            ),
            BoundStatement(
                text="CREATE TABLE auth_sessions (uid TEXT, profile_uid TEXT)"
            ),
            BoundStatement(
                text="INSERT INTO users VALUES (?, ?, ?)", values=("1", "bee", "en")
            ),
            BoundStatement(
                text="INSERT INTO auth_sessions VALUES (?, ?)", values=("s", "1")
            ),
        )
        self.assertEqual(
            await fetch(self.app, find_name(queries, self.app, "1"), *create),
            [("bee",)],
        )
        joined = join_names(
            queries, space.profiles.name, space.sessions.fk_profile(), space.profiles
        )
        self.assertEqual(await fetch(self.app, joined), [("bee",)])

    async def test_the_queries_of_an_addon_take_a_shard(self) -> None:
        for project, table in (
            (self.auth, "auth_activities_202612"),
            (self.app, "log_202612"),
        ):
            with self.subTest(table):
                queries = project.sql.databases.default.queries
                activities = project.sql.schema.auth.activities.get_shard("202612")
                quote = queries.quote_name
                rows = await fetch(
                    project,
                    list_actors(queries, project, "202612"),
                    BoundStatement(
                        text=f"CREATE TABLE {quote(activities)} (uid TEXT, who TEXT)"
                    ),
                    BoundStatement(
                        text=f"INSERT INTO {quote(activities)} VALUES (?, ?)",
                        values=("1", "bee"),
                    ),
                )
                self.assertEqual(rows, [("bee",)])

    async def test_a_table_is_joined_with_itself_by_its_reference(self) -> None:
        categories = self.app.sql.schema.shop.categories
        queries = self.app.sql.databases.default.queries
        rows = await fetch(
            self.app,
            list_parents(queries, categories.title, categories.fk_parent(), categories),
            BoundStatement(
                text="CREATE TABLE shop_categories"
                " (uid TEXT, parent_uid TEXT, title TEXT)"
            ),
            BoundStatement(
                text="INSERT INTO shop_categories VALUES (?, ?, ?)",
                values=("1", None, "root"),
            ),
            BoundStatement(
                text="INSERT INTO shop_categories VALUES (?, ?, ?)",
                values=("2", "1", "leaf"),
            ),
        )
        self.assertEqual(rows, [("root",)])


# What mypy takes and refuses, checked by `make lint`: never called. Each
# `type: ignore` is a line that must be an error, else mypy reports the ignore
# unused. Inside the function: the wrong space would not be made at run time.
def check_types(
    project: AuthProject, app: AppProject, queries: SqliteQueriesUnit
) -> None:
    space = project.sql.schema.auth
    profiles = space.profiles
    orders = app.sql.schema.shop.orders
    t.assert_type(profiles.uid, BoundSqlColumn)
    t.assert_type(profiles.get_pk(), tuple[BoundSqlColumn, ...])
    t.assert_type(space.sessions.fk_profile(), SqlForeignKey[AuthProfilesTable])
    categories = app.sql.schema.shop.categories
    t.assert_type(categories.fk_parent(), SqlForeignKey[ShopCategoriesTable])
    t.assert_type(app.sql.schema.auth.profiles, AppProfilesTable)
    t.assert_type(app.sql.schema.auth.profiles.locale, BoundSqlColumn)

    # of no shard at run time alone: mypy takes it
    queries.quote_name(space.activities)
    t.assert_type(space.activities.get_shard("1"), AuthActivitiesTable)
    shard = app.sql.schema.auth.activities.get_shard("1")
    t.assert_type(shard, AppActivitiesTable)
    t.assert_type(shard.trace, BoundSqlColumn)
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

    fk = space.sessions.fk_profile()
    name = profiles.name
    join_names(queries, name, fk, orders)  # type: ignore[misc]
    join_names(
        queries, name, space.sessions.profile_uid, profiles  # type: ignore[arg-type]
    )
    list_parents(queries, name, fk, space.sessions)  # type: ignore[misc]
    space.sessions.fk_prof()  # type: ignore[attr-defined]

    profiles.name = profiles.uid  # type: ignore[assignment]
    queries.quote_name(AuthProfilesTable.uid)  # type: ignore[arg-type]
    queries.quote_name(profiles.locale)  # type: ignore[attr-defined]
    orders.status  # type: ignore[attr-defined]
    queries.quote_name(project.sql.schema.auth)  # type: ignore[arg-type]
