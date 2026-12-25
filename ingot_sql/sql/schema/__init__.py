"""
The schema: the names of tables and columns in code, a mirror of the structure
of the database and no more, no types nor constraints. The tables of one addon
make a :class:`SqlSpace`, a slot of :class:`SqlSchemaUnit`, ``sql.schema`` of
a project::

    class AuthProfilesTable(SqlTable):
        tbl_name = "auth_profiles"
        uid = SqlColumn("uid")
        name = SqlColumn("name")

        @t.override
        def get_pk(self) -> tuple[BoundSqlColumn, ...]:
            return (self.uid,)


    class AuthSpace(SqlSpace):
        profiles = AuthProfilesTable()


    class AuthSqlSchemaUnit(SqlSchemaUnit):
        auth = Slot(AuthSpace)
"""

__all__ = (
    "BaseSqlName",
    "BoundSqlColumn",
    "SqlColumn",
    "SqlForeignKey",
    "SqlSchemaUnit",
    "SqlShardedTable",
    "SqlSpace",
    "SqlTable",
    "sql_foreign_key",
)

from ingots.puer import Unit

from .columns import BoundSqlColumn, SqlColumn
from .foreign_keys import SqlForeignKey, sql_foreign_key
from .names import BaseSqlName
from .spaces import SqlSpace
from .tables import SqlShardedTable, SqlTable


class SqlSchemaUnit(Unit):
    """
    The spaces of the project, a slot each: an application merges those of
    its addons by inheritance.
    """
