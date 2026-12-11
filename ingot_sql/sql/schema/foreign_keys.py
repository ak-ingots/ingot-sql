"""
The references: a method of a table gives a :class:`SqlForeignKey` and is
marked by :func:`sql_foreign_key`. The key of a table is its ``get_pk``.
"""

__all__ = ("SqlForeignKey", "sql_foreign_key")

import typing as t
from collections.abc import Callable

from .columns import BoundSqlColumn

if t.TYPE_CHECKING:
    from .tables import SqlTable

# not ``class SqlForeignKey[...]``: the parameter would be inferred covariant,
# and a method given two tables would settle on their common base
TableType = t.TypeVar("TableType", bound="SqlTable")
SelfType = t.TypeVar("SelfType", bound="SqlTable")


class SqlForeignKey(t.Generic[TableType]):
    """The columns of a table referring to the key of another, or of its own."""

    def __init__(self, references: type[TableType], *columns: BoundSqlColumn) -> None:
        self._references = references
        self._columns = columns

    def get_references(self) -> type[TableType]:
        """The class of the table referred to, or the one it replaces."""
        return self._references

    def get_columns(self) -> tuple[BoundSqlColumn, ...]:
        """The referring columns, in the order of the key referred to."""
        return self._columns


def sql_foreign_key(
    method: Callable[[SelfType], SqlForeignKey[TableType]],
) -> Callable[[SelfType], SqlForeignKey[TableType]]:
    """Marks a method of a table, for its space to check what it refers to."""
    setattr(method, "tbl_foreign_key", True)
    return method
