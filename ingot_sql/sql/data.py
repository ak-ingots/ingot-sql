"""
The data of the statements: :class:`BaseSqlName`, a name put into a
template, :class:`SqlName`, one made by hand, :data:`SqlValue`, what a
statement may be given, and :class:`Statement`, what the runners take.
"""

__all__ = ("BaseSqlName", "SqlName", "SqlValue", "Statement")

import dataclasses
import typing as t


class BaseSqlName:
    """
    A name of a table or a column, a param of
    :meth:`~ingot_sql.sql.BaseSqlTemplate.build` put into the text, quoted by
    the dialect.
    """

    def get_name(self) -> str:
        """The name as it is, not quoted."""
        raise NotImplementedError(f"{type(self).__qualname__}.get_name")


class SqlName(BaseSqlName):
    """
    A name as it is: given by hand, or, as a
    :class:`~ingot_sql.sql.schema.BoundSqlColumn`, by the schema.
    """

    def __init__(self, name: str) -> None:
        self._name = name

    @t.override
    def get_name(self) -> str:
        return self._name


# what every driver binds: a date, a ``UUID``, a ``Decimal`` goes as one of these
type SqlValue = str | int | float | bytes | None


@dataclasses.dataclass(frozen=True)
class Statement[DialectType, RowType = tuple[t.Any, ...]]:
    """
    What the runners take and the driver gets: the text in its style of
    placeholders, ``?``, ``%s`` or ``$1``, and the values in their order.
    ``DialectType``, the dialect of the text, and ``RowType`` are markers for
    mypy alone. :meth:`~ingot_sql.sql.BaseSqlTemplate.build` makes it; one made by hand
    is not checked, its text on its author. Its ``repr`` shows no values.
    """

    text: str
    values: tuple[t.Any, ...] = dataclasses.field(default=(), repr=False)
