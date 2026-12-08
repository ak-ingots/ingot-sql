"""
The queries of a dialect: the builders that make its statements, pure, no
database needed; ``db.queries`` of a database.
"""

__all__ = (
    "BaseSqlBuilder",
    "SqlQueriesUnit",
    "SqlQuote",
    "SqlSyntax",
    "SqlTemplateBuilder",
)

from ingots.puer import Slot, Unit

from .base import BaseSqlBuilder
from .data import SqlQuote, SqlSyntax
from .template import SqlTemplateBuilder


class SqlQueriesUnit[DialectType](Unit):
    """
    The builders of a dialect, ``DialectType`` its marker. The slots are
    declared by type alone: a subclass of a backend fills each with a class
    of its own::

        class SqliteSqlQueriesUnit(SqlQueriesUnit[Sqlite]):
            sql = Slot(SqliteSqlTemplateBuilder)

    An application adds its builders, or replaces one, in a subclass of that.
    The project holding the unit has ``SqlConfigs`` among its settings.
    """

    sql: "Slot[SqlTemplateBuilder[DialectType]]"
