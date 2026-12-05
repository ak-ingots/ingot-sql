# ingot-sql Changelog

ingot-sql is rewritten from scratch starting with 0.7.0; versions up to
0.6.0 on TestPyPI and 0.1.0 on PyPI are the previous implementation.

<!-- towncrier release notes start -->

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
