# ingot-sql

[![PyPI](https://img.shields.io/pypi/v/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![Python](https://img.shields.io/pypi/pyversions/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![ci](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/ak-ingots/ingot-sql/blob/main/LICENSE)

<!-- Links must be absolute: this README also renders on PyPI. -->

SQL databases in Ingots applications, not an ORM: a backend picked once as
`sql.databases.default`, and the transactions, the statements built by the
dialect of the database with their values bound, the rows read as they come
and the errors written once for any backend, the driver at hand. SQLite in
the core, on aiosqlite; MySQL and PostgreSQL in addons of their own. An
addon of [Ingots](https://github.com/ak-ingots/ingots).

**Status:** pre-alpha. The databases, their transactions and errors, the
statements of a template, SQLite and the contract of a backend. Next, the
builders of the typical statements, an insert, an upsert, a table created,
and the tables they need.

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

A statement is built by the database first, then run by a transaction:

```python
from ingot_sql.sql import Sql, SqlIntegrityError

db = await self.project.sql.databases.default
statement = db.queries.sql.build(
    Sql("INSERT INTO users VALUES ({}, {})", name, age)
)
try:
    async with db.transaction() as tx:
        await tx.execute(statement)
except SqlIntegrityError:
    ...  # the name is taken
```

A transaction holds a connection of the pool alone; it commits when its
block ends and rolls back when an exception, a cancellation too, leaves it.
`execute`, `fetch_one` and `fetch_all` take a `Statement`, never a template
nor a `str`.

### Build statements

`Sql` is a template, of no dialect; `db.queries.sql.build(sql)` gives the
`Statement` of the database, its `text` in the placeholders of the driver and
its `values`. It needs no connection: a test compares it, a log shows its
text, and its `repr` shows no values.

```python
from ingot_sql.sql import Sql, SqlName

adult = Sql("age >= {}", 18)
statement = db.queries.sql.build(
    Sql(
        "SELECT {} FROM {} WHERE {} AND note <> '{}'",
        SqlName("name"),
        SqlName("users"),
        adult,
    )
)
statement.text    # SELECT "name" FROM "users" WHERE age >= ? AND note <> '{}'
statement.values  # (18,)
```

- `{}` marks a value, bound by the driver, never put into the text. The text
  of a template is code: a value of a request goes among the values.
- A value that is a `Sql` is a fragment put in its place; one that is a
  `SqlName` is a name of a table or a column, quoted by the dialect.
- A string literal and a quoted name pass as written, their braces too.
  Outside them and the comments `{{` and `}}` are the braces themselves.
- A comment does not reach the driver: a space takes its place, and braces in
  it are no placeholders. An optimizer hint, `/*+`, is refused, as dropping
  it would change what the query does. `SQL_KEEP_COMMENTS` keeps comments as
  written, for the tags of a log or the hints. The code of MySQL in a comment,
  `/*!` or `/*M!`, never reaches the driver: write it without the comment. To
  keep comments for one database, override
  `_is_keeping_comments()` in its template builder.
- A template unfit is refused by `build`, `SqlStatementError`: the values not
  matching the placeholders, a brace alone, a quote or a comment not closed,
  a hint as above, a NUL character in a text or a name,
  a placeholder of the driver written by hand (`?`, `:name`), a fragment
  changing what the text around it means.

A statement carries its dialect, for mypy: one built by a database of another
dialect is refused. `SqliteStatement[RowType]` of
`ingot_sql.contrib.aiosqlite` is `Statement[Sqlite, RowType]`. Code written
once for any backend is generic over it:

```python
import typing as t

from ingot_sql.sql.databases import BaseSqlDatabase


async def add_user[DialectType](
    db: BaseSqlDatabase[t.Any, DialectType], name: str
) -> None:
    statement = db.queries.sql.build(Sql("INSERT INTO users (name) VALUES ({})", name))
    async with db.transaction() as tx:
        await tx.execute(statement)
```

On `project.sql.databases.default` of `SqlProject`, of no backend yet, the
dialect is `Any` and nothing is checked.

The builders of a database are its own, `db.queries`; they read the configs
of the project, which has `SqlConfigs` among them. An application replaces
one, or adds its own, in a subclass of the queries unit of the backend, and
gives that unit to its databases:

```python
import typing as t

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    SqliteQueriesUnit,
    SqliteTemplateBuilder,
)
from ingots.puer import Slot


class AppSqlTemplateBuilder(SqliteTemplateBuilder):
    @t.override
    def _quote_name(self, name: str) -> str:
        return "`" + name.replace("`", "``") + "`"


class AppSqlQueriesUnit(SqliteQueriesUnit):
    sql = Slot(AppSqlTemplateBuilder)


class AppDatabase(DefaultSqliteDatabase):
    queries = Slot(AppSqlQueriesUnit)
```

### Read the rows

```python
query = db.queries.sql.build(
    Sql[tuple[str, int]]("SELECT name, age FROM users ORDER BY name")
)
async with db.transaction() as tx, tx.fetch_all(query) as rows:
    async for name, age in rows:          # str, int
        writer.writerow((name, age))
```

`Sql[tuple[str, int]]` tells the type of a row, `tuple[Any, ...]` if not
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
builder or a runner; `error.sql` is what was refused, the template or the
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
| `SQL_KEEP_COMMENTS` | `False` | whether the comments of a template reach the driver |
| `SQLITE_DEFAULT_PATH` | `:memory:` | the file of the database |
| `SQLITE_DEFAULT_TIMEOUT` | `5.0` | the seconds to wait for a lock held by another connection |
| `SQLITE_DEFAULT_POOL_SIZE` | `1` | the connections of the pool; one for a database in memory |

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
