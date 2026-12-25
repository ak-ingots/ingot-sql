`SqlDatabaseContract` proves that `fetch_all` reads its rows as they come and closes them when its block is left by an error: a backend that reads them all first fails it.
