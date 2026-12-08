"""
The statements: :class:`Sql`, a template as the code writes it,
:class:`SqlName` a name put into it, :class:`Statement` as sent, which a
builder of ``ingot_sql.sql.queries`` makes of them.
"""

__all__ = ("Sql", "SqlName", "Statement")

import dataclasses
import typing as t


class Sql[RowType = tuple[t.Any, ...]]:
    """
    The template of a statement or of a fragment of one, of no dialect.
    ``{}`` marks a value, bound by the driver, never put into the text; a
    value that is a ``Sql`` is a fragment, put in its place, its values
    numbered with the rest; one that is a :class:`SqlName` is quoted. ``{{``
    and ``}}`` are the braces themselves; in a literal or a quoted name every
    brace passes as written. A comment is not sent unless
    ``SQL_KEEP_COMMENTS`` says so, and a brace in it is no placeholder::

        adult = Sql("age >= {}", 18)
        Sql("SELECT name FROM users WHERE {} AND name LIKE {}", adult, "b%")

    The text is code, a ``LiteralString``: a value of a request goes among
    the values, never into an f-string of the text. mypy takes any ``str``
    for it; pyright refuses one.

    ``RowType`` is the type of a row of a query, ``tuple[t.Any, ...]`` if
    not told: ``fetch_one`` and ``fetch_all`` give rows of it, run on the
    statement built::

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
    What the runners take and the driver gets: the text in its style of
    placeholders, ``?``, ``%s`` or ``$1``, and the values in their order.
    ``DialectType``, the dialect of the text, and ``RowType`` are markers for
    mypy alone. A builder makes it; one made by hand is not checked, its text
    on its author. Its ``repr`` shows no values.
    """

    text: str
    values: tuple[t.Any, ...] = dataclasses.field(repr=False)
