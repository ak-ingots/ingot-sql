# ingot-sql

[![PyPI](https://img.shields.io/pypi/v/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![Python](https://img.shields.io/pypi/pyversions/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![ci](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/ak-ingots/ingot-sql/blob/main/LICENSE)

<!-- Links must be absolute: this README also renders on PyPI. -->

SQL databases in Ingots applications, not an ORM: a backend picked once as
`sql.databases.default`, and the transactions, the statements written once with
the marks and the names of the dialect and run with their values bound, the
rows read as they come and the errors written once for any backend, the driver
at hand. SQLite in the core, on aiosqlite; MySQL and PostgreSQL in addons of
their own. An addon of [Ingots](https://github.com/ak-ingots/ingots).

**Status:** pre-alpha. The databases, their transactions and errors, the
statements, the schema of the names of tables and columns, SQLite and the
contract of a backend. Next, the builders of the typical statements, an
insert, an upsert, a table created.

## For Consumers

### Install

```sh
uv add "ingot-sql[aiosqlite]"   # the core and SQLite
```

### Integrate

An application of Ingots has its own configs, settings, logging, SQL and
command line; each takes the class of the backend among its bases:

```python
# app/project.py
from ingot_sql.contrib.aiosqlite import (
    SqliteConfigs,
    SqliteProject,
    SqliteSettingsUnit,
    SqliteSqlUnit,
)
from ingot_sql.logging import SqlLoggingUnit
from ingots.defaults.cli import CliUnit
from ingots.puer import Slot

from .commands import StatementCommand


class AppConfigs(SqliteConfigs):
    pass


class AppSettingsUnit(SqliteSettingsUnit):
    configs = Slot(AppConfigs)


class AppLoggingUnit(SqlLoggingUnit):
    project: "AppProject"


class AppSqlUnit(SqliteSqlUnit):
    pass


class AppCliUnit(CliUnit):
    statement = Slot(StatementCommand)


class AppProject(SqliteProject):
    env_configs_prefix = "APP"
    settings = Slot(AppSettingsUnit)
    logging = Slot(AppLoggingUnit)
    sql = Slot(AppSqlUnit)
    cli = Slot(AppCliUnit)
```

`SqliteProject` binds SQLite: its `sql.databases.default` is a
`DefaultSqliteDatabase` of the configs `SQLITE_DEFAULT_*`. The slot of the core,
in `SqlProject`, is abstract: a backend binds it, and an application on
another inherits the project of that backend instead. With other addons,
their classes join the same bases, `class AppConfigs(SqliteConfigs,
HttpConfigs)`, and so on, as the
[addon guide](https://github.com/ak-ingots/ingots/blob/main/docs/defaults/addon.md)
of Ingots shows.

### Run statements

A statement is a text ready for its driver, made once and kept by the module
or the object that uses it, then bound to the values of each call. `db.queries`
tells what differs by dialect: `generate_placeholders()`, the marks of the
values, an iterator without end of which `next()` gives the mark of the next
value, and `quote_name(name)`, a table or a column of the
[schema](#name-tables-and-columns) as it goes into the text. A text is
written, then, once for any dialect, and the object that keeps it takes the
database:

```python
# app/commands.py
import dataclasses
import typing as t
from argparse import ArgumentParser, Namespace

from ingot_sql.sql import BoundStatement, Statement
from ingot_sql.sql.databases import BaseSqlDatabase, SqlTransaction
from ingot_sql.sql.schema import SqlColumn, SqlTable
from ingots.defaults.cli import BaseCommand

if t.TYPE_CHECKING:
    from .project import AppProject


class UsersTable(SqlTable):
    tbl_name = "users"
    name = SqlColumn("name")


class UsersStorage[DialectType]:
    """Prepares its statements once, for the database it is given."""

    def __init__(self, db: BaseSqlDatabase[t.Any, DialectType]) -> None:
        users = UsersTable()
        quote = db.queries.quote_name
        marks = db.queries.generate_placeholders()
        self._create = BoundStatement[DialectType](
            text=f"CREATE TABLE {quote(users)}"
            f" ({quote(users.name)} VARCHAR(100) PRIMARY KEY)"
        )
        self._add: Statement[DialectType, str] = Statement(
            f"INSERT INTO {quote(users)} ({quote(users.name)}) VALUES ({next(marks)})"
        )
        # a new text, a new iterator: the marks of a driver that numbers them
        # start at the first
        marks = db.queries.generate_placeholders()
        self._find: Statement[DialectType, str] = Statement(
            f"SELECT {quote(users.name)} FROM {quote(users)}"
            f" WHERE {quote(users.name)} = {next(marks)}"
        )

    def bind_find(self, name: str) -> BoundStatement[DialectType]:
        return self._find.bind(name)

    async def create_table(self, tx: SqlTransaction[t.Any, DialectType]) -> None:
        await tx.execute(self._create)

    async def add(self, tx: SqlTransaction[t.Any, DialectType], name: str) -> None:
        await tx.execute(self._add.bind(name))

    async def find(
        self, tx: SqlTransaction[t.Any, DialectType], name: str
    ) -> str | None:
        row = await tx.fetch_one(self._find.bind(name))
        # the shape of the row is known here, where the text is written
        return None if row is None else str(row[0])


@dataclasses.dataclass
class StatementCliArgs:
    name: str


class StatementCommand(BaseCommand):
    """Adds a user and reads it back, showing the statement that reads."""

    cli_description = "Runs a statement on SQLite in memory and shows it."
    cli_is_quiet = True
    cli_args: StatementCliArgs
    project: "AppProject"

    @t.override
    @classmethod
    def _cli_prepare_parser(cls, parser: ArgumentParser) -> None:
        parser.add_argument("statement_name", metavar="NAME")

    @t.override
    @classmethod
    def _cli_build_args(cls, namespace: Namespace) -> StatementCliArgs:
        return StatementCliArgs(name=namespace.statement_name)

    @t.override
    async def _run(self) -> None:
        db = await self.project.sql.databases.default
        users = UsersStorage(db)
        name = self.cli_args.name
        async with db.transaction() as tx:
            await users.create_table(tx)
            await users.add(tx, name)
            bound = users.bind_find(name)
            print(f"text: {bound.text}")
            print(f"values: {bound.values}")
            print(f"name: {await users.find(tx, name)}")
```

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
uv run python -m app statement "o'bee"
```

The last prints the three lines of the command, `text:`, `values:` and
`name:`: the text of the statement, the value apart from it, and the name read
back, quote and all.

A transaction holds a connection of the pool alone; it commits when its
block ends and rolls back when an exception, a cancellation too, leaves it.
The rollback is waited for, 5 seconds at most, then the connection is closed,
which on SQLite waits for the lock its last statement waits for. A
cancellation, a timeout too, that comes within the commit leaves unknown
whether it was done: before trying again, look, or write so that twice is as
once.
An error of a statement is caught around the block, never within it to go on:
after any on PostgreSQL, after a deadlock on MySQL, the statements that follow
and the commit are refused by a `SqlDatabaseError`, all of the block rolled
back:

```python
try:
    async with db.transaction() as tx:
        await users.add(tx, name)
except SqlIntegrityError:
    ...  # the name is taken
```

`execute`, `fetch_one` and `fetch_all` take a `BoundStatement`, which
`bind()` of a `Statement` gives, never a `Statement` nor a `str`: mypy refuses
both. A `Statement` bound twice gives two `BoundStatement` of one text, each
with its values.

An application that knows its backend writes the text of its driver as it is,
and `SqliteStatement[str, int]` of `ingot_sql.contrib.aiosqlite` is
`Statement[Sqlite, str, int]`:

```python
AGE_BY_NAME = Statement[Sqlite, str]("SELECT age FROM users WHERE name = ?")

row = await tx.fetch_one(AGE_BY_NAME.bind("bee"))
```

The rules of a statement:

- **The text is code of its author alone.** A `Statement` reads nothing of
  it: that it suits the dialect, and that its marks are those of the values it
  declares, in number and order, is the promise of its author. mypy checks the
  dialect and the values given to `bind`, never the text; at run time the
  driver refuses what does not match, `SqlDatabaseError`, for `fetch_all` at the
  first row read. Test each statement on a real database of each backend it is
  for, with a `str` holding a quote among its values. Give the data of outside
  to `bind`, never to an f-string; a name goes through `quote_name`, which
  quotes whatever is in it.
- **A value is what the driver binds**: `str`, `int`, `float`, `bytes` and
  `None` for any driver. For code of any dialect the caller converts a date, a
  `Decimal` or a `UUID` to one of these; PostgreSQL alone also binds a `UUID`
  and a list. `bind` checks nothing at run time.
- **A pattern is a value**: `LIKE` and a mark, `"b%"` as its value. A text for
  any dialect holds no `%`: psycopg wants it doubled, and mysql-connector takes
  a literal `%s`, in quotes too, for a mark.
- **A mark is never put in quotes**, never `WHERE name = '%s'`. SQLite and
  PostgreSQL refuse such a text, and the connector of MySQL puts the values
  into the text on the client, each `%s`, a quoted one too: a value holding a
  quote gets out of the quotes, `" OR 1=1 -- "` is every row. A number hides
  the slip, so a test with a `str` finds it.
- A name holding what its driver cannot carry is refused by `quote_name`,
  `SqlStatementError`: a NUL character by every dialect, `%s` by MySQL.

A text of its own on each call, a search with optional conditions, an `IN` of
as many values as given, is made as a `BoundStatement` at once, with the marks
of one iterator, there being nothing to keep:

```python
quote = db.queries.quote_name
marks = db.queries.generate_placeholders()
listed = ", ".join(itertools.islice(marks, len(names)))
bound = BoundStatement[Sqlite](
    text=f"SELECT count(*) FROM {quote(users)} WHERE {quote(users.name)} IN ({listed})",
    values=tuple(names),
)
```

Pieces of one text, each with its values, are joined by hand, their marks
taken from one iterator in the order of the values.

On `project.sql.databases.default` of `SqlProject`, of no backend yet, the
dialect is `Any` and nothing is checked.

#### Replace how a database quotes

A database takes its queries from a unit, `queries`; an application replaces
how its databases mark and quote by a subclass of the unit of the backend with
`_quote_name()` or `_generate_placeholders()`, and plugs it into its database:

```python
import typing as t

from ingot_sql.contrib.aiosqlite import DefaultSqliteDatabase, SqliteQueriesUnit
from ingots.puer import Slot


class AppQueriesUnit(SqliteQueriesUnit):
    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


class AppDatabase(DefaultSqliteDatabase):
    queries = Slot(AppQueriesUnit)
```

A backend gives both, and adds to `FORBIDDEN_IN_NAMES` what its driver cannot
carry. `quote_name()` and `generate_placeholders()` are final: the hooks are
overridden, never those.

### Name tables and columns

The schema holds the names of tables and columns in one place, typed, so that
an application can rename them. It is no more than that: no types, defaults,
indexes nor constraints, which belong to the migrations, and nothing checks
that the database has what it says.

An addon declares its tables, makes a space of them, and gives the space a
slot of its schema unit:

```python
import typing as t

from ingot_sql.project import SqlProject
from ingot_sql.sql import SqlUnit, Statement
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


def prepare_find_name[DialectType](
    queries: BaseSqlQueriesUnit[DialectType], project: AuthProject
) -> Statement[DialectType, str]:
    profiles = project.sql.schema.auth.profiles
    quote, marks = queries.quote_name, queries.generate_placeholders()
    return Statement(
        f"SELECT {quote(profiles.name)} FROM {quote(profiles)}"
        f" WHERE {quote(profiles.uid)} = {next(marks)}"
    )
```

- A table and a column on it are names of a text: `quote_name` takes them. A
  column read on the class, `AuthProfilesTable.uid`, is its declaration, no
  name: mypy refuses it. A table has `list_columns()`, in the order declared;
  the attributes starting with `tbl_` are the table's, so no column takes one.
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
class, with its columns; keep it through a statement, since the columns of two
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
query = Statement[Sqlite]("SELECT name, age FROM users ORDER BY name")
async with db.transaction() as tx, tx.fetch_all(query.bind()) as rows:
    async for name, age in rows:          # a tuple
        writer.writerow((name, age))
```

A row is a `tuple[Any, ...]`: the code that wrote the text knows its shape and
names the types where it reads them. The driver gives the types it gives, a
`Decimal` for a `SUM` of MySQL.

The rows come as they are read, a batch of the driver held at a time; the
cursor closes when the block of `fetch_all` ends, read to the end or not. No
other statement runs in the block, on any backend: MySQL reads one result at
a time. A list or an aggregate is the caller's, `[row async for row in rows]`;
`fetch_one` gives the first row or none, read the cheapest way of the driver.

### Errors

Every error is a `SqlError`. Those of the driver are translated by their
code, kept as `error.code`, the error of the driver, if there is one, their
cause:

- `SqlIntegrityError`: a constraint refused the change, a unique key, a
  foreign key, a column not null, a check;
- `SqlTransientError`: the transaction may succeed run again, a lock not
  taken in time, a deadlock, the connection lost; the retry is the caller's;
- `SqlDatabaseError`: the rest of the driver, a syntax, a table missing.

`SqlStatementError` is a statement unfit, found before the driver, by
`quote_name`, a runner or a backend, of more values than its server takes;
`error.sql` is what was refused, the name or the
bound statement. An error of the block of a transaction leaves it as it is. No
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
