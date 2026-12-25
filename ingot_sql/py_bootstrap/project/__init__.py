"""A project that runs SQL: the settings, the logging, the SQL unit and the
project of an application or a package, over `ingots/project`."""

__all__ = ("DESCRIPTION", "INCLUDES", "NEXT_STEPS", "Params")

from py_bootstrap import params

DESCRIPTION = (
    "A project over SQL on SQLite: its settings, logging and SQL units, the "
    "project, an entry point and a test; with no name, a flat application"
)

INCLUDES = ["ingots/project"]

NEXT_STEPS = """
The project binds SQLite (`SqliteProject`), which needs the extra `aiosqlite`:
`uv add "ingot-sql[aiosqlite]"`. An application on another backend inherits
the project of its addon instead, `ingot-mysql` or `ingot-postgresql`, in
the same places.

The database `sql.databases.default` reads `SQLITE_DEFAULT_PATH` (the file,
`:memory:` by default), `SQLITE_DEFAULT_TIMEOUT` and `SQLITE_DEFAULT_POOL_SIZE`,
with the prefix of the project: `APP_` of a flat application, and of a
package `INGOT_`, inherited from the project it extends, unless that sets its
own. `SQL_LOGGING_LEVEL` is the level of the logger `ingot_sql`.

The names of the tables and columns of the application go into
`@CLASS_NAME@SqlSchemaUnit`, a slot of `sql.schema` each (`SqlSpace`).
`settings list` shows the configs.
"""


class Params(params.Params):
    """Everything comes from `ingots/project`."""
