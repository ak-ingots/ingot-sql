The test of `SqlDatabaseContract` that cancels a transaction at many moments failed now
and then on a server still at a `COMMIT` whose client had left.
