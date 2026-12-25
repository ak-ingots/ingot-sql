# ingot-sql

[![PyPI](https://img.shields.io/pypi/v/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![Python](https://img.shields.io/pypi/pyversions/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![ci](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/ak-ingots/ingot-sql/blob/main/LICENSE)

<!-- Links must be absolute: this README also renders on PyPI. -->

SQL databases in Ingots applications, not an ORM: a backend picked once as
`sql.databases.default`, and the transactions, the statements built by the
`BaseSqlTemplate` of the backend with their values bound, the rows read as they come
and the errors written once for any backend, the driver at hand. SQLite in
the core, on aiosqlite; MySQL and PostgreSQL in addons of their own. An
addon of [Ingots](https://github.com/ak-ingots/ingots).

**Status:** pre-alpha. The databases, their transactions and errors, the
templates of statements, the schema of the names of tables and columns,
SQLite and the contract of a backend. Next, the builders of the typical
statements, an insert, an upsert, a table created.

## For Consumers

### Install

```sh
uv add "ingot-sql[aiosqlite]"   # the core and SQLite
```

### Integrate

An application of Ingots has its own configs, settings, logging and project;
each takes the class of the backend among its bases:

```python
# app/project.py
import typing as t

from ingot_sql.contrib.aiosqlite import (
    SqliteConfigs,
    SqliteProject,
    SqliteSettingsUnit,
)
from ingot_sql.logging import SqlLoggingUnit
from ingots.puer import Slot


class AppConfigs(SqliteConfigs):
    pass


class AppSettingsUnit(SqliteSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(SqlLoggingUnit):
    project: "AppProject"


class AppProject(SqliteProject):
    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
```

`SqliteProject` binds SQLite: its `sql.databases.default` is a
`DefaultSqliteDatabase` of the configs `SQLITE_DEFAULT_*`. The slot of the core,
in `SqlProject`, is abstract: a backend binds it, and an application on
another inherits the project of that backend instead. With other addons,
their classes join the same bases, `class AppConfigs(SqliteConfigs,
HttpConfigs)`, and so on, as the
[addon guide](https://github.com/ak-ingots/ingots/blob/main/docs/defaults/addon.md)
of Ingots shows.

The application runs through its own `__main__.py`:

```python
# app/__main__.py
import sys

from ingots.defaults.cli import CommandRunner
from ingots.defaults.logging import configure_startup_logging

from .project import AppProject

configure_startup_logging()
sys.exit(CommandRunner(AppProject).run())
```

```sh
uv run python -m app settings list    # the configs, SQLITE_* among them
uv run python -m app logging info     # the loggers, ingot_sql among them
```

### Run statements

A statement is built first, from a template, then run by a transaction:

```python
from ingot_sql.contrib.aiosqlite import SqliteTemplate
from ingot_sql.sql import SqlIntegrityError

ADD_USER = SqliteTemplate("INSERT INTO users VALUES ({}, {})")

db = await self.project.sql.databases.default
statement = ADD_USER.build(name, age)
try:
    async with db.transaction() as tx:
        await tx.execute(statement)
except SqlIntegrityError:
    ...  # the name is taken
```

A transaction holds a connection of the pool alone; it commits when its
block ends and rolls back when an exception, a cancellation too, leaves it.
`execute`, `fetch_one` and `fetch_all` take a `Statement`, never a template
nor a `str`. A statement written by hand, `Statement(text, values)`, is as
good, its text on its author.

### Build statements

A backend has its `BaseSqlTemplate`, `SqliteTemplate` for SQLite: a template, made anywhere,
declared once, and checked when made, so that a bad one at the top of a
module fails at its import. `build(*params)` gives a `Statement`, its `text`
in the placeholders of the driver and its `values`. It needs no connection: a
test compares it, a log shows its text, and its `repr` shows no values.

```python
from ingot_sql.contrib.aiosqlite import SqliteTemplate
from ingot_sql.sql import SqlName

ADULT = SqliteTemplate("age >= {}")
SELECT = SqliteTemplate("SELECT {} FROM {} WHERE {}")

statement = SELECT.build(SqlName("name"), SqlName("users"), ADULT.build(18))
statement.text    # 'SELECT "name" FROM "users" WHERE  age >= ? '
statement.values  # (18,)
```

- `{}` takes one param, in order. A value, of `SqlValue` (`str`, `int`,
  `float`, `bytes`, `None`: a date or a `UUID` is given as one), is bound by the
  driver, never put into the text. A `BaseSqlName` is a name of a table or a
  column, put into the text, quoted by the dialect: a table or a column of
  the [schema](#name-tables-and-columns), or an `SqlName` made by hand. A
  `Statement` of the same dialect is a fragment: its text between two spaces, its values in their
  place.
- **The text of a template is code of its author alone.** Give the data of
  outside as params, the names from your own code, never by an f-string or a
  concatenation: the check below catches slips, not those, and mypy takes any
  `str` for a `LiteralString`. Test each new template on a real database.
- `BaseSqlTemplate` reads no SQL, so it refuses what could change the place of a
  placeholder or add one of the driver, `SqlStatementError` when the template
  is made: `'`, `"`, a backtick, `$`, `--`, `/*`, a NUL character, a brace
  outside `{}`, a digit right after one; SQLite also `[`, `?`, `:`, `@`, `#`.
  A literal is a value, `LIKE {}` with `"b%"`.
- `build` refuses params not matching the placeholders in number and a name
  holding a NUL character. The type of a value is not checked at run time:
  the driver refuses what it cannot bind, `SqlDatabaseError` when the
  statement runs.

A statement carries its dialect, for mypy: one of another dialect is refused,
as a statement run or as a fragment. `SqliteStatement[RowType]` of
`ingot_sql.contrib.aiosqlite` is `Statement[Sqlite, RowType]`.

Code written once for any backend takes the `BaseSqlTemplate` of the database,
`db.queries.create_template(text)` makes it of the class of its backend, a new
one each call: keep those to be used again. The annotation names the row:

```python
import typing as t

from ingot_sql.sql import BaseSqlTemplate, SqlName
from ingot_sql.sql.databases import BaseSqlDatabase


async def find_age[DialectType](
    db: BaseSqlDatabase[t.Any, DialectType], name: str
) -> int | None:
    template: BaseSqlTemplate[DialectType, tuple[int]] = db.queries.create_template(
        "SELECT {} FROM {} WHERE {} = {}"
    )
    statement = template.build(SqlName("age"), SqlName("users"), SqlName("name"), name)
    async with db.transaction() as tx:
        row = await tx.fetch_one(statement)
    return None if row is None else row[0]
```

On `project.sql.databases.default` of `SqlProject`, of no backend yet, the
dialect is `Any` and nothing is checked.

An application replaces the `BaseSqlTemplate` of a database, in a subclass of the queries
unit of the backend that it gives to its databases:

```python
import typing as t

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    SqliteQueriesUnit,
    SqliteTemplate,
)
from ingots.puer import Slot


class AppTemplate[RowType = tuple[t.Any, ...]](SqliteTemplate[RowType]):
    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


class AppQueriesUnit(SqliteQueriesUnit):
    @t.override
    def create_template(self, text: t.LiteralString) -> AppTemplate[t.Any]:
        return AppTemplate(text)


class AppDatabase(DefaultSqliteDatabase):
    queries = Slot(AppQueriesUnit)
```

### Name tables and columns

The schema holds the names of tables and columns in one place, typed, so that
an application can rename them. It is no more than that: no types, defaults,
indexes nor constraints, which belong to the migrations, and nothing checks
that the database has what it says.

An addon declares its tables, makes a space of them, and gives the space a
slot of its schema unit:

```python
import typing as t

from ingot_sql.contrib.aiosqlite import SqliteStatement, SqliteTemplate
from ingot_sql.project import SqlProject
from ingot_sql.sql import SqlUnit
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
from ingots.puer import Slot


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


class AuthSpace(SqlSpace):
    profiles = AuthProfilesTable()
    sessions = AuthSessionsTable()


class AuthSqlSchemaUnit(SqlSchemaUnit):
    auth = Slot(AuthSpace)


class AuthSqlUnit(SqlUnit):
    schema = Slot(AuthSqlSchemaUnit)


class AuthProject(SqlProject):
    sql = Slot(AuthSqlUnit)


FIND_NAME = SqliteTemplate("SELECT {} FROM {} WHERE {} = {}")


def find_name(project: AuthProject, uid: str) -> SqliteStatement:
    profiles = project.sql.schema.auth.profiles
    return FIND_NAME.build(profiles.name, profiles, profiles.uid, uid)
```

- A table and a column on it are names of a statement. A column read on the
  class, `AuthProfilesTable.uid`, is its declaration, no name: mypy refuses
  it. A table has `list_columns()`, in the order declared; the attributes
  starting with `tbl_` are the table's, so no column takes one.
- The key is `get_pk()`, a tuple of columns, one or several, empty by
  default.
- A reference is a method marked `@sql_foreign_key`, giving
  `SqlForeignKey[T]`: the class of the table referred to, its own too, and
  the columns referring to its key. A method relating two tables takes
  `SqlForeignKey[T]` and `T`, and mypy refuses a reference to another table.
- A space is the tables of one addon, closed: a reference of one of them is
  to one of them, by its whole key, `TypeError` when the class is made
  otherwise. Columns naming a table of another space make no reference.

Many tables of one shape, a month of a log each, are one `SqlShardedTable`,
declared as any table and held by its space:

```python
class AuthActivitiesTable(SqlShardedTable):
    tbl_name = "auth_activities"
    uid = SqlColumn("uid")
    who = SqlColumn("who")
```

`get_shard("202612")` gives the table `auth_activities_202612`, of the same
class, with its columns; keep it through a query, since the columns of two
shards are not equal. The table of the space is of no shard and is no name:
its `get_name` raises `SqlStatementError`, at run time, mypy taking it. Which
shards there are, and which one a key goes to, is of the storage.

An application renames and extends by inheritance, and merges the schemas of
its addons, here with a `ShopSqlSchemaUnit` of another; the queries of the
addons follow:

```python
class AppProfilesTable(AuthProfilesTable):
    tbl_name = "users"
    name = SqlColumn("login")
    locale = SqlColumn("locale")


class AppAuthSpace(AuthSpace):
    profiles = AppProfilesTable()


class AppSqlSchemaUnit(AuthSqlSchemaUnit, ShopSqlSchemaUnit):
    auth = Slot(AppAuthSpace)
```

`AppSqlSchemaUnit` goes into the slot `schema` of the SQL unit of the
application, which goes into `sql` of its project.

### Read the rows

```python
query = SqliteTemplate[tuple[str, int]]("SELECT name, age FROM users ORDER BY name")
async with db.transaction() as tx, tx.fetch_all(query.build()) as rows:
    async for name, age in rows:          # str, int
        writer.writerow((name, age))
```

`SqliteTemplate[tuple[str, int]]` tells the type of a row, `tuple[Any, ...]` if not
told; the statement built keeps it, `fetch_one` and `fetch_all` give rows of
it, and mypy checks their use. It is the promise of the author of the query,
not a check: the driver gives the types it gives, a `Decimal` for a `SUM` of
MySQL.

The rows come as they are read, a batch of the driver held at a time; the
cursor closes when the block of `fetch_all` ends, read to the end or not. No
other statement runs in the block, on any backend: MySQL reads one result at
a time. A list or an aggregate is the caller's, `[row async for row in rows]`;
`fetch_one` gives the first row or none, read the cheapest way of the driver.

### Errors

Every error is a `SqlError`. Those of the driver are translated by their
code, kept as `error.code`, the error of the driver their cause:

- `SqlIntegrityError`: a constraint refused the change, a unique key, a
  foreign key, a column not null, a check;
- `SqlTransientError`: the transaction may succeed run again, a lock not
  taken in time, a deadlock, the connection lost; the retry is the caller's;
- `SqlDatabaseError`: the rest of the driver, a syntax, a table missing.

`SqlStatementError` is a statement unfit, found before the driver, by a
`BaseSqlTemplate` or a runner; `error.sql` is what was refused, the template or the
statement. An error of the block of a transaction leaves it as it is. No
error tells the values of its statement.

### The driver

`tx.connection` is the connection of the driver, typed by the backend,
`aiosqlite.Connection` for SQLite, in the same transaction: for what the core
does not do. A database holds a pool of connections, opened when it is
first awaited, each to one block at a time, one lost replaced when next
needed. `SqliteDatabase` opens a connection per thread of aiosqlite,
`SQLITE_DEFAULT_POOL_SIZE` of them, one for a database in memory; a subclass
sets each connection up by `_prepare_connection()`, `PRAGMA journal_mode =
WAL` for one, the foreign keys enforced by default.

### Test a backend

A backend runs the contract of a database, `SqlDatabaseContract` of
`ingot_sql.testing.contracts`, telling the project and how a lock is held
from outside it:

```python
class AppDatabaseTestCase(SqlDatabaseContract, ProjectTestCase):
    server = ProjectFixture(AppProject, configs={"SQLITE_DEFAULT_PATH": path})

    async def create_project(self) -> SqlProject:
        return self.server

    @contextlib.asynccontextmanager
    async def hold_lock(self) -> AsyncIterator[None]:
        ...
```

### Configs

Set as environment variables with the prefix of the project
(`APP_SQLITE_DEFAULT_PATH`), in a `--configs-file` or with `--config`.

| Name | Default | Meaning |
|---|---|---|
| `SQL_LOGGING_LEVEL` | `INFO` | the level of the logger of the addon, `ingot_sql` |
| `SQLITE_DEFAULT_PATH` | `:memory:` | the file of the database |
| `SQLITE_DEFAULT_TIMEOUT` | `5.0` | the seconds to wait for a lock held by another connection |
| `SQLITE_DEFAULT_POOL_SIZE` | `1` | the connections of the pool; one for a database in memory |

### Bootstraps

The addon ships the bootstrap of a project over SQL, of the domain `ingot-sql`
of [ak-py-bootstrap](https://ak-py-bootstrap.readthedocs.io/en/stable/); the
tool needs `ingot-sql` next to it:

```sh
uvx --from ak-py-bootstrap --with "ingot-sql[aiosqlite]" bootstrap describe ingot-sql/project
```

`ingot-sql/project` writes the project of an application on SQLite, over
`ingots/project` (which it includes, with its `--name` and `--parent`): the
settings, logging and SQL units over those of the addon, the schema with no
space yet, an entry point and a test. With no name it is a flat application;
with one, a package:

```sh
uvx --from ak-py-bootstrap --with "ingot-sql[aiosqlite]" bootstrap build ingot-sql/project \
    --name demo-shop --parent shop
```

## Development

Requires [uv](https://docs.astral.sh/uv/) and `make`; uv fetches the
interpreters it needs.

```sh
make                 # the target list
make check           # everything CI runs: lint, test, coverage, wheel-test, cl-check
make format          # black
make all             # build the sdist and the wheel into dist/
```

- Every change users should know about adds a news fragment to `changelog.d/`
  (see [its README](https://github.com/ak-ingots/ingot-sql/blob/main/changelog.d/README.md)).
- A release is a pull request setting the version (`uv version X.Y.Z`) and
  collating the changelog (`make cl-build VERSION=X.Y.Z`), then the tag
  `vX.Y.Z` on `main`: the `release` workflow publishes the tested build to
  TestPyPI, then to PyPI. Run by hand, it rehearses on TestPyPI only.

## License

[Apache 2.0](https://github.com/ak-ingots/ingot-sql/blob/main/LICENSE).
