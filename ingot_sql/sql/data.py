"""
The data of the statements: :class:`SqlName`, a name put into a template,
:data:`SqlValue`, what a statement may be given, and :class:`Statement`, what
the runners take.
"""

__all__ = ("SqlName", "SqlValue", "Statement")

import dataclasses
import typing as t


@dataclasses.dataclass(frozen=True)
class SqlName:
    """
    A name of a table or a column, a param of
    :meth:`~ingot_sql.sql.BaseSqlTemplate.build` put into the text, quoted by
    the dialect.
    """

    name: str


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
