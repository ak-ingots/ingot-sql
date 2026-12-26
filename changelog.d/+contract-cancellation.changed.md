For authors of backends: `_rollback` must hold when there is no transaction, since it is
called too after a `BEGIN` that failed and a `COMMIT` cancelled; one that raises there
loses its connection. `SqlDatabaseContract` cancels a transaction at many moments and
proves that none is left open.
