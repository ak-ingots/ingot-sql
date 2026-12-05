# ingot-sql

[![PyPI](https://img.shields.io/pypi/v/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![Python](https://img.shields.io/pypi/pyversions/ingot-sql.svg)](https://pypi.org/project/ingot-sql/)
[![ci](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ak-ingots/ingot-sql/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](https://github.com/ak-ingots/ingot-sql/blob/main/LICENSE)

<!-- Links must be absolute: this README also renders on PyPI. -->

SQL databases in Ingots applications, not an ORM: a backend picked once as
`sql.databases.default`, and the transactions, the statements with their
values bound, the rows read as they come and the errors written once for any
backend, the driver at hand. SQLite in the core, on aiosqlite; MySQL and
PostgreSQL in addons of their own. An addon of
[Ingots](https://github.com/ak-ingots/ingots).

**Status:** pre-alpha. The databases, their transactions and errors, SQLite
and the contract of a backend. Next, the backend of MySQL, `ingot-mysql`;
then tables that are their records too and typical queries compiled to SQL
you can read.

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

```python
from ingot_sql.sql import Sql, SqlIntegrityError

db = await self.project.sql.databases.default
try:
    async with db.transaction() as tx:
        await tx.execute(Sql("INSERT INTO users VALUES ({}, {})", name, age))
except SqlIntegrityError:
    ...  # the name is taken
```

A transaction holds a connection of the pool alone; it commits when its
block ends and rolls back when an exception, a cancellation too, leaves it.
`{}` marks a value, bound by the driver in its own style, never put into the
text: the text is code, a value of a request goes among the values. A value
that is a `Sql` is a fragment put in its place,
`Sql("SELECT name FROM users WHERE {}", Sql("age >= {}", 18))`.
`db.compile(sql)` shows what the driver gets, with no database.

### Read the rows

```python
query = Sql[tuple[str, int]]("SELECT name, age FROM users ORDER BY name")
async with db.transaction() as tx, tx.fetch_all(query) as rows:
    async for name, age in rows:          # str, int
        writer.writerow((name, age))
```

`Sql[tuple[str, int]]` tells the type of a row, `tuple[Any, ...]` if not
told; `fetch_one` and `fetch_all` give rows of it, and mypy checks their
use. It is the promise of the author of the query, not a check: the driver
gives the types it gives, a `Decimal` for a `SUM` of MySQL.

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

`SqlStatementError` is a statement unfit, found before the driver. An error
of the block of a transaction leaves it as it is. No error tells the values
of its statement.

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
