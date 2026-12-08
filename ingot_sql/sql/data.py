"""
The statements: :class:`Sql` as the code writes it, :class:`SqlName` a name
put into it, :class:`Statement` as sent.
"""

__all__ = ("Sql", "SqlName", "Statement")

import dataclasses
import typing as t


class Sql[RowType = tuple[t.Any, ...]]:
    """
    A statement or a fragment of one. ``{}`` marks a value, bound by the
    driver, never put into the text; a value that is a ``Sql`` is a
    fragment, put in its place, its values numbered with the rest. ``{{``
    and ``}}`` are the braces themselves::

        adult = Sql("age >= {}", 18)
        Sql("SELECT name FROM users WHERE {} AND name LIKE {}", adult, "b%")

    The text is code, a ``LiteralString``: a value of a request goes among
    the values, never into an f-string of the text. mypy takes any ``str``
    for it; pyright refuses one.

    ``RowType`` is the type of a row of a query, ``tuple[t.Any, ...]`` if
    not told: ``fetch_one`` and ``fetch_all`` give rows of it::

        Sql[tuple[str, int]]("SELECT name, age FROM users ORDER BY name")

    It is a promise of its author, not a check: the driver gives the types
    it gives, a ``Decimal`` for a ``SUM`` of MySQL, and the tests against
    the server tell a promise broken.
    """

    __slots__ = ("_text", "_values")

    def __init__(self, text: t.LiteralString, *values: t.Any) -> None:
        self._text = text
        self._values = values

    @property
    def text(self) -> str:
        return self._text

    @property
    def values(self) -> tuple[t.Any, ...]:
        return self._values

    @t.override
    def __repr__(self) -> str:
        # the values may be secrets: a password, a code
        return f"Sql({self._text!r})"


@dataclasses.dataclass(frozen=True)
class SqlName:
    """
    A name of a table or a column, a value of a :class:`Sql` that a template
    builder puts into the text, quoted by its dialect.
    """

    name: str


@dataclasses.dataclass(frozen=True)
class Statement[DialectType, RowType = tuple[t.Any, ...]]:
    """
    What goes to the driver: the text in its style of placeholders, ``?``,
    ``%s`` or ``$1``, and the values in their order. ``DialectType``, the
    dialect of the text, and ``RowType`` are markers for mypy alone.
    """

    text: str
    values: tuple[t.Any, ...] = dataclasses.field(repr=False)
