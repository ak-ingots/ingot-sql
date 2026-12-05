"""The project of SQLite: what an application on SQLite inherits from."""

__all__ = ("SqliteProject",)

from ingots.puer import Slot

from ingot_sql.project import SqlProject

from .databases import SqliteSqlUnit
from .settings import SqliteSettingsUnit


class SqliteProject(SqlProject):
    """
    The project of the addon with SQLite bound: :class:`SqliteSettingsUnit`
    and :class:`SqliteSqlUnit`, its ``sql.databases.default`` a
    ``DefaultSqliteDatabase``.
    """

    settings = Slot(SqliteSettingsUnit)
    sql = Slot(SqliteSqlUnit)
