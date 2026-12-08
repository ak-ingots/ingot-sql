"""The base of the builders."""

__all__ = ("BaseSqlBuilder",)

import typing as t

from ingots.puer import Entity

from ..data import Sql, Statement

if t.TYPE_CHECKING:
    from . import SqlQueriesUnit


class BaseSqlBuilder[DialectType](Entity):
    """
    A builder of statements of a dialect, in a slot of a
    :class:`~ingot_sql.sql.queries.SqlQueriesUnit`, stateless. A subclass
    has a ``build`` of its own, taking what its statement needs, and renders
    by :meth:`_render`::

        class CountBuilder(BaseSqlBuilder[Sqlite]):
            def build(self, table: str) -> Statement[Sqlite, tuple[int]]:
                return self._render(
                    Sql("SELECT count(*) FROM {}", SqlName(table))
                )
    """

    parent: "SqlQueriesUnit[DialectType]"

    def _render[RowType](self, sql: Sql[RowType]) -> Statement[DialectType, RowType]:
        """The statement of a template, by the template builder of the unit."""
        return self.parent.sql.build(sql)
