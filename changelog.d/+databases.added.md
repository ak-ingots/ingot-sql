The databases: `SqlUnit` in `SqlProject`, `sql.databases.default` abstract;
`BaseSqlDatabase`, a component holding the pool of a backend, its transactions committed at the end of
their block and rolled back on an error or a cancellation; `Sql` statements
with `{}` for their values, bound, fragments put in place, `compile()`;
`execute`, `fetch_all` streaming the rows in a block, `fetch_one`; the errors
`SqlStatementError`, `SqlDatabaseError`, `SqlIntegrityError` and
`SqlTransientError`, the code of the driver kept; the connection of the
driver at hand. SQLite on aiosqlite in `ingot_sql.contrib.aiosqlite`, the
extra `aiosqlite`, `SqliteProject` and its configs `SQLITE_DEFAULT_*`. The
contract of a backend, `SqlDatabaseContract`.
