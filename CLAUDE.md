# CLAUDE.md

Guidance for Claude Code in this repository. Keep it under 200 lines and do not
repeat what README, `docs/` or the ADRs say: link to them.

## What this is

`ingot-sql`: an addon of [Ingots](https://github.com/ak-ingots/ingots) for SQL
databases, not an ORM: a backend picked once as `sql.databases.default`, the
transactions, statements and errors written once for any backend, SQLite in
its contrib; MySQL and PostgreSQL are addons of their own on its base.
A library (ADR 0003), Python >= 3.14, part of the
[ak-ingots](https://github.com/ak-ingots) ecosystem; the meta repository
`ingots-libs` holds the ecosystem-wide decisions in `docs/adr/`.

## Layout

- `project.py`: `SqlProject`, with `SqlSettingsUnit` and the configs
  `SQL_*` (`settings.py`), `SqlLoggingUnit` (`logging.py`, the logger
  `ingot_sql`) and `SqlUnit` (`sql/`).
- `sql/`: `SqlUnit`; `statements.py`, `Statement`,
  a text made once for a dialect, bound by `bind()`, and `BoundStatement`, the
  text with its values, which a runner takes; `errors.py`; `databases/`,
  `SqlDatabasesUnit` (the slot `default` abstract), `BaseSqlDatabase`
  (`base.py`, a component and a unit of `queries`, its pool, its final flow
  and the hooks of a backend), `BaseSqlRunner` and `SqlTransaction`
  (`runners.py`), which take a `BoundStatement` of the dialect.
- `sql/schema/`: `SqlSchemaUnit`, the slot `sql.schema`, of the spaces;
  `names.py`, `BaseSqlName`, what a table and a bound column are;
  `columns.py`, `SqlColumn` and `BoundSqlColumn`; `foreign_keys.py`,
  `SqlForeignKey` and `sql_foreign_key`; `tables.py`, `SqlTable` and
  `SqlShardedTable`; `spaces.py`, `SqlSpace`.
- `sql/queries/`: `BaseSqlQueriesUnit`, `generate_placeholders()` and
  `quote_name()`, final, over the hooks of a backend. A database holds them,
  `db.queries`.
- `contrib/aiosqlite/`: SQLite under the extra `aiosqlite`, the same set a
  backend addon gives: `SqliteDatabase`, `DefaultSqliteDatabase`,
  `SqliteConfigs`, `SqliteSettingsUnit`, `SqliteSqlDatabasesUnit`,
  `SqliteSqlUnit`, `SqliteProject`; the dialect (`queries.py`), `Sqlite`,
  `SqliteStatement`, `SqliteQueriesUnit`.
- `testing/contracts/`: `SqlDatabaseContract`, run by `tests/contrib/test_aiosqlite.py`
  on a file; `tests/test_readme.py` runs the README for consumers.
- `py_bootstrap/`, the domain `ingot-sql` of `bootstrap`: `project/`
  (`ingot-sql/project`, including `ingots/project` and owning its files that
  differ: `project.py`, `settings.py`, `logging.py`, `sql.py`), its templates
  and the test in `tests/`; the `Params` are those of `ingots.py_bootstrap`;
  the templates are plain, and no tool of the checks reads them (`*.tmpl`).
- `python -m ingot_sql` runs the addon on its own (prefix `INGOT`).

## Commands

Everything goes through `make` (run `make` alone for the target list); uv
provides the environments and interpreters.

```bash
make check        # what CI runs: lint, test, coverage, wheel-test, cl-check
make lint         # black --check, isort --check, flake8, mypy --strict
make test         # unittest on the working tree
make coverage     # the same under coverage; fails below 99%
make wheel-test   # unittest on the built wheel, PYTHONS="3.14 3.15"
make format       # isort, black
```

One test: `uv run python -m unittest tests.test_canary.CanaryTestCase`.

## Rules

The rules of every package, the commits, GitHub, the releases, the code
and the comments, are in the `CLAUDE.md` of the meta repository
(`ingots-libs`, next to this one) and in its `docs/adr/`. Of this package:

- A unit lives in the `__init__.py` of its package, as in `ingots.defaults`,
  and a class takes the prefix `Sql`, so that an application imports it
  under its own name.
- Versions start at 0.7.0: the name holds older releases, up to 0.6.0 on
  TestPyPI and 0.1.0 on PyPI, and a version is published only once.
- The supported interpreters are listed in three places with nothing linking
  them: `PYTHONS` in the Makefile, the classifiers and the `wheel` matrix in
  `.github/workflows/ci.yml`. Change them together.

## Design

The settings of an addon are documented in `ingots`:
`docs/defaults/settings.md` and `docs/defaults/addon.md`.
The design of the databases is `docs/design/sql-databases/` of the meta
repository; of the statements of a dialect and their builders to
come among them, `docs/design/sql-layer/`; of the schema,
`docs/design/sql-schema/`.
