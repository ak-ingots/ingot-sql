"""The project of the addon: what an application inherits from."""

__all__ = ("SqlProject",)

from ingots.defaults import Project
from ingots.puer import Slot

from .logging import SqlLoggingUnit
from .settings import SqlSettingsUnit
from .sql import SqlUnit


class SqlProject(Project):
    """
    The project of the defaults with the addon's :class:`SqlSettingsUnit`,
    :class:`SqlLoggingUnit` and SQL, :class:`SqlUnit`, its database
    abstract: an application inherits the project of a backend,
    ``SqliteProject`` of ``ingot_sql.contrib.aiosqlite`` for one, and sets
    its own ``env_configs_prefix``; the addon run on its own
    (``python -m ingot_sql``) keeps the prefix of the defaults, ``INGOT``.
    """

    settings = Slot(SqlSettingsUnit)
    logging = Slot(SqlLoggingUnit)
    sql = Slot(SqlUnit)
