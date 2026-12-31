# ingot-sql Changelog

ingot-sql is rewritten from scratch starting with 0.7.0; versions up to
0.6.0 on TestPyPI and 0.1.0 on PyPI are the previous implementation.

<!-- towncrier release notes start -->

## [0.18.0] - 2026-12-31
### Added
- The contract `SqlDatabaseContract` checks that rows written beside an error caught within a transaction are kept or told lost.

### Changed
- Moved on to ingots 0.43.

### Fixed
- `get_shard("")` of a `SqlShardedTable` is a table of no shard, no more named by a trailing `_`.

## [0.17.1] - 2026-12-26
### Fixed
- The test of `SqlDatabaseContract` that cancels a transaction at many moments failed now
  and then on a server still at a `COMMIT` whose client had left.

## [0.17.0] - 2026-12-26
### Changed
- For authors of backends: `_rollback` must hold when there is no transaction, since it is
  called too after a `BEGIN` that failed and a `COMMIT` cancelled; one that raises there
  loses its connection. `SqlDatabaseContract` cancels a transaction at many moments and
  proves that none is left open.
- Moved on to ingots 0.42.

### Fixed
- A cancellation within `BEGIN`, `COMMIT` or the rollback gave the connection back to the
  pool within its transaction: SQLite in memory refused every transaction after it. What
  was left open is now rolled back, within 5 seconds, or the connection is closed. A
  cancellation while the pool closed a connection lost its place for good, and with none
  left every transaction waited forever.

## [0.16.0] - 2026-12-25
### Changed
- **Breaking:** a statement is a text made once and bound to the values of each call; the templates are gone, with no alias. From 0.15.0:

    - `Statement(text, values)`, what the runners take, is `BoundStatement(text=..., values=...)`. `Statement[Dialect, *Values](text)` is new: the text alone, whose `bind(*values)` gives a `BoundStatement`. Its type arguments, and those of `SqliteStatement`, were the row and are now the values: mypy does not tell an old annotation left as it was.
    - `SqliteTemplate("... {} ...").build(name, value)` and `db.queries.create_template(text)`: write the text, `db.queries.quote_name(name)` for a name and `next(marks)`, of `marks = db.queries.generate_placeholders()`, for a value, then `Statement(text).bind(value)`. A fragment given as a param: join the pieces by hand, their marks from one iterator, their values in its order.
    - A template refused quotes, comments and `%` in its text; nothing reads a text now. Never put a mark in quotes: on MySQL that is an injection. A wrong number of values was a `SqlStatementError` of `build`, it is a `SqlDatabaseError` when the statement runs.
    - `fetch_one` and `fetch_all` give `tuple[Any, ...]`.
    - `SqlName` and `SqlValue` are gone; `BaseSqlName` is in `ingot_sql.sql.schema`. `SqlStatementError.for_table` is `for_name`.
    - A backend gives `_generate_placeholders()` and `_quote_name()` in its queries unit, and `FORBIDDEN_IN_NAMES`. `SqlDatabaseContract` has new cases: hostile names, a statement bound twice, values that do not match the text.
- `SqlDatabaseContract` proves that `fetch_all` reads its rows as they come and closes them when its block is left by an error: a backend that reads them all first fails it.

## [0.15.0] - 2026-12-25
### Added
- Added the bootstrap `ingot-sql/project`, a project over SQL on SQLite: its settings, logging and SQL units, the project, an entry point and a test, flat or as a package.

### Changed
- On ingots 0.41.

## [0.14.0] - 2026-12-24
### Added
- Added the schema, `ingot_sql.sql.schema`: the names of tables and columns declared once, `SqlTable` with its columns, its key `get_pk()` and its references `SqlForeignKey`, a `SqlSpace` of them per addon in a `SqlSchemaUnit`, the slot `sql.schema`, which an application merges, renames and extends. Many tables of one shape are one `SqlShardedTable`, a shard taken by `get_shard(key)`. A template takes any `BaseSqlName`.

### Changed
- **Breaking:** `SqlName` was a dataclass; it lost its public `name`, its equality and its hash by value, and is read by `get_name()`. `SqlStatementError.sql` may be a `SqlTable`, made by `SqlStatementError.for_table`.
- On ingots 0.40.

## [0.13.0] - 2026-12-11
### Changed
- **Breaking:** `Sql` is `BaseSqlTemplate`, the base of the template of a backend, `SqliteTemplate` for SQLite: `SqliteTemplate("age >= {}")` holds a text alone, and `build(*params)` gives a `Statement`, in place of `Sql(text, *values)` and `db.queries.sql.build(sql)`. A param is a value of the new `SqlValue`, `str`, `int`, `float`, `bytes` or `None` (a date, a `UUID` or a `Decimal` is converted by the caller), a `SqlName` or a `Statement` of the same dialect, a fragment. `db.queries.create_template(text)` is the `BaseSqlTemplate` of the backend of a database, for code of any dialect. A template reads no SQL and is refused when made if it holds `'`, `"`, a backtick, `$`, `--`, `/*`, NUL, a brace outside `{}` or a digit right after `{}`, SQLite also `[`, `?`, `:`, `@`, `#`: literals are values now, and `{{` and `}}` are gone; a NUL in a `SqlName` is refused. `SqlQueriesUnit` is `BaseSqlQueriesUnit`, only a frame for the units of the backends, and `SqliteSqlQueriesUnit` is `SqliteQueriesUnit`; a backend overrides `create_template` of its queries unit, and `_get_placeholder` and `_quote_name` of its `BaseSqlTemplate`. `SqlDatabaseContract` builds by `db.queries.create_template(text)` and no longer checks literals and comments.

### Removed
- **Breaking:** `SqlTemplateBuilder`, `SqliteSqlTemplateBuilder`, `BaseSqlBuilder`, `SqlSyntax` and `SqlQuote`, and the slot `sql` of `BaseSqlQueriesUnit`: `db.queries.create_template(text)` gives the template of the backend.

## [0.12.0] - 2026-12-08
### Added
- `ingot_sql.sql.queries`: the builders of the statements of a dialect, `SqlQueriesUnit` with `SqlTemplateBuilder`, and `SqlName` for the names of tables and columns. The template builder passes literals, quoted names and comments as written, and refuses a statement whose driver would read a placeholder it did not put. `Statement` is typed by its dialect, `Statement[DialectType, RowType]`.

### Changed
- **Breaking:** the runners (`execute`, `fetch_one`, `fetch_all`) take a `Statement` built by the database, `db.queries.sql.build(sql)`, never a `Sql`. Braces inside a string literal, a quoted name or a comment are no longer doubled: they pass as written, so `'{{}}'` stays `'{{}}'`, and `'{}'` takes no value. `BaseSqlDatabase`, `BaseSqlRunner` and `SqlTransaction` take a second type argument, the dialect: `BaseSqlDatabase[ConnectionType, DialectType]`. A database is a unit too, its slot `queries` filled by a backend: `SqliteSqlQueriesUnit` for SQLite, with `Sqlite`, `SqliteStatement` and `SqliteSqlTemplateBuilder`. `SqlStatementError.sql` is the template refused by a builder, or the statement refused by a runner. `SqlDatabaseContract` asks a backend for `db.queries`, checks that literals, comments and quoted names reach the server, and that a runner's refusal holds the statement.

### Removed
- **Breaking:** `db.compile` and the hooks `_get_placeholder` and `_escape_literal` of `BaseSqlDatabase`: `db.queries.sql.build(sql)` builds a statement, and a dialect overrides the two hooks in its `SqlTemplateBuilder`.

## [0.11.0] - 2026-12-05
### Added
- The databases: `SqlUnit` in `SqlProject`, `sql.databases.default` abstract;
  `BaseSqlDatabase`, a component holding the pool of a backend, its
  transactions committed at the end of their block and rolled back on an error
  or a cancellation; `Sql` statements with `{}` for their values, bound,
  fragments put in place, `compile()`, typed by their rows, `Sql[tuple[str,
  int]]`; `execute`, `fetch_all` streaming the rows in a block, `fetch_one`;
  the errors `SqlStatementError`, `SqlDatabaseError`, `SqlIntegrityError` and
  `SqlTransientError`, the code of the driver kept; the connection of the
  driver at hand. SQLite on aiosqlite in `ingot_sql.contrib.aiosqlite`, the
  extra `aiosqlite`, `SqliteProject` and its configs `SQLITE_DEFAULT_*`. The
  contract of a backend, `SqlDatabaseContract`.

### Changed
- On ingots 0.39: the base of the commands running an operation in
  `ingots.defaults.cli`.
- `ingot_sql.settings` and `ingot_sql.logging` are modules:
  `SqlConfigs` is imported from `ingot_sql.settings`.

## [0.10.0] - 2026-11-14
### Changed
- Moved on to ingots 0.34.

## [0.9.0] - 2026-11-10
### Changed
- Moved on to ingots 0.33. The units of the addon are named by their kind, as
  ADR 0014 of the ecosystem says: `SqlSettings` is `SqlSettingsUnit`,
  `SqlLogging` `SqlLoggingUnit`.

## [0.8.0] - 2026-11-01
### Changed
- Moved on to ingots 0.32.

## [0.7.0] - 2026-10-23
### Added
- Started ingot-sql, an addon of Ingots for SQL databases, for `ingots` 0.30.1 and later 0.30 releases. Its skeleton: `SqlProject`, the project of the defaults with the addon's `SqlSettings`, whose `SqlConfigs` add `SQL_LOGGING_LEVEL`, and `SqlLogging`, which adds the logger `ingot_sql` at that level; `python -m ingot_sql` runs it on its own. The development automation of the ecosystem comes with it: `make check` (lint, tests on the working tree and on the built wheel for every supported Python, coverage, changelog check), towncrier news fragments, and the `ci` and `release` workflows.
