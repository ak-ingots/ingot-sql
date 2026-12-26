A cancellation within `BEGIN`, `COMMIT` or the rollback gave the connection back to the
pool within its transaction: SQLite in memory refused every transaction after it. What
was left open is now rolled back, within 5 seconds, or the connection is closed. A
cancellation while the pool closed a connection lost its place for good, and with none
left every transaction waited forever.
