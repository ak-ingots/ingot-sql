# ingot-sql Changelog

ingot-sql is rewritten from scratch starting with 0.7.0; versions up to
0.6.0 on TestPyPI and 0.1.0 on PyPI are the previous implementation.

<!-- towncrier release notes start -->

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
