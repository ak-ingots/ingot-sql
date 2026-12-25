**Breaking:** a statement is a text made once and bound to the values of each call; the templates are gone, with no alias. From 0.15.0:

  - `Statement(text, values)`, what the runners take, is `BoundStatement(text=..., values=...)`. `Statement[Dialect, *Values](text)` is new: the text alone, whose `bind(*values)` gives a `BoundStatement`. Its type arguments, and those of `SqliteStatement`, were the row and are now the values: mypy does not tell an old annotation left as it was.
  - `SqliteTemplate("... {} ...").build(name, value)` and `db.queries.create_template(text)`: write the text, `db.queries.quote_name(name)` for a name and `next(marks)`, of `marks = db.queries.generate_placeholders()`, for a value, then `Statement(text).bind(value)`. A fragment given as a param: join the pieces by hand, their marks from one iterator, their values in its order.
  - A template refused quotes, comments and `%` in its text; nothing reads a text now. Never put a mark in quotes: on MySQL that is an injection. A wrong number of values was a `SqlStatementError` of `build`, it is a `SqlDatabaseError` when the statement runs.
  - `fetch_one` and `fetch_all` give `tuple[Any, ...]`.
  - `SqlName` and `SqlValue` are gone; `BaseSqlName` is in `ingot_sql.sql.schema`. `SqlStatementError.for_table` is `for_name`.
  - A backend gives `_generate_placeholders()` and `_quote_name()` in its queries unit, and `FORBIDDEN_IN_NAMES`. `SqlDatabaseContract` has new cases: hostile names, a statement bound twice, values that do not match the text.
