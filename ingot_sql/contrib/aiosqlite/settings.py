"""The configs of SQLite, ``SQLITE_*``, and the settings unit holding them."""

__all__ = ("SqliteConfigs", "SqliteSettingsUnit")

from ingots.defaults.settings.configs import FloatConfig, IntConfig, StrConfig
from ingots.puer import Slot

from ingot_sql.settings import SqlConfigs, SqlSettingsUnit


class SqliteConfigs(SqlConfigs):
    """
    The configs of the core with those of SQLite. ``SQLITE_DEFAULT_*`` are
    those of the default database: another takes configs of its own,
    ``SQLITE_<NAME>_*``.
    """

    SQLITE_DEFAULT_PATH = StrConfig(":memory:")
    SQLITE_DEFAULT_TIMEOUT = FloatConfig(5.0)
    SQLITE_DEFAULT_POOL_SIZE = IntConfig(1)


class SqliteSettingsUnit(SqlSettingsUnit):
    """The settings unit, with :class:`SqliteConfigs`."""

    configs = Slot(SqliteConfigs)
