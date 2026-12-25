"""
The columns: one is declared on the class of its table, as a
:class:`SqlColumn`, and bound on a table, as a :class:`BoundSqlColumn`, which
alone is a name of a statement.
"""

__all__ = ("BoundSqlColumn", "SqlColumn")

import typing as t

from .names import BaseSqlName

if t.TYPE_CHECKING:
    from .tables import SqlTable


class SqlColumn:
    """
    A column as a table declares it: on the class of the table the column
    itself, on a table a :class:`BoundSqlColumn`.
    """

    def __init__(self, name: str) -> None:
        self._name = name

    @t.overload
    def __get__(self, table: None, owner: type) -> t.Self: ...

    @t.overload
    def __get__(self, table: "SqlTable", owner: type) -> "BoundSqlColumn": ...

    def __get__(
        self, table: "SqlTable | None", owner: type
    ) -> "t.Self | BoundSqlColumn":
        if table is None:
            return self
        return BoundSqlColumn(self._name, table)

    def __set__(self, table: "SqlTable", value: t.Never) -> None:
        """Read only: a table is shared by all who query it."""
        raise AttributeError(f"{table.tbl_name}: a column is read only")


class BoundSqlColumn(BaseSqlName):
    """
    A column of a table, what a statement takes: made anew at each access,
    equal by its table and name.
    """

    def __init__(self, name: str, table: "SqlTable") -> None:
        self._name = name
        self._table = table

    @t.override
    def __eq__(self, other: object) -> bool:
        if type(other) is not type(self):
            return NotImplemented
        return other._table is self._table and other._name == self._name

    @t.override
    def __hash__(self) -> int:
        return hash((self._table, self._name))

    @t.override
    def get_name(self) -> str:
        return self._name

    def get_table(self) -> "SqlTable":
        return self._table
