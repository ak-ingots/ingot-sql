"""
The settings of the addon: its configs, named ``SQL_*``, and the settings
unit of the defaults with them.
"""

__all__ = ("SqlConfigs", "SqlSettingsUnit")

import logging

from ingots.defaults.settings import SettingsUnit
from ingots.defaults.settings.configs import BoolConfig, Configs, LogLevelConfig
from ingots.puer import Slot


class SqlConfigs(Configs):
    """
    The configs of the defaults with those of the core of SQL; a backend
    adds its own, ``SqliteConfigs`` for one.
    """

    SQL_LOGGING_LEVEL = LogLevelConfig(logging.INFO)
    SQL_KEEP_COMMENTS = BoolConfig(False)


class SqlSettingsUnit(SettingsUnit):
    """The settings unit, with the addon's :class:`SqlConfigs`."""

    configs = Slot(SqlConfigs)
