"""
The statement of a dialect, :class:`Statement`, made once and bound often, and
:class:`BoundStatement`, the same with the values of a call, what the runners
take.
"""

__all__ = ("BoundStatement", "Statement")

import dataclasses
import typing as t


# no ``frozen``: one is made on every call, and it makes that dearer
@dataclasses.dataclass(slots=True, kw_only=True, eq=False)
class BoundStatement[DialectType]:
    """
    What the runners take and the driver gets: the text in the placeholders of
    its dialect, and the values in their order, made for one call.
    ``DialectType``, the dialect of the text, is a marker for mypy alone. A
    :class:`~ingot_sql.sql.Statement` gives one by ``bind``; a text of its own
    on each call is made as one at once. Its ``repr`` shows the text, no
    values.
    """

    text: str
    values: tuple[t.Any, ...] = dataclasses.field(default=(), repr=False)


class Statement[DialectType, *ValuesType]:
    """
    A text ready for the driver of one dialect, made once, kept, and bound to
    the values of each call by :meth:`bind`. ``DialectType``, the dialect, and
    ``ValuesType``, the values in order, are markers for mypy alone::

        marks = db.queries.generate_placeholders()
        text = f"SELECT age FROM users WHERE name = {next(marks)}"
        find = Statement[Sqlite, str](text)
        row = await tx.fetch_one(find.bind("bee"))

    It reads nothing of its text: that the text suits the dialect, and that its
    placeholders are those of ``ValuesType`` in number and order, is the
    promise of its author; the driver refuses what does not match, when the
    statement runs. Test each statement on a real database, a ``str`` among
    its values holding a quote.

    A text is code of its author alone: the data of outside goes to ``bind``,
    never into an f-string; a name goes through ``quote_name``. A placeholder
    is never put in quotes: SQLite and PostgreSQL refuse such a text, and the
    connector of MySQL, which puts the values into the text itself, lets the
    value out of the quotes. A text for any dialect holds no ``%``, which
    psycopg reads: a pattern is a value.
    """

    # a class, no dataclass: it has a behaviour
    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text

    @t.override
    def __repr__(self) -> str:
        return f"{type(self).__qualname__}({self.text!r})"

    def bind(self, *values: *ValuesType) -> BoundStatement[DialectType]:
        """
        The statement for one call. mypy checks the values; at run time
        nothing does.
        """
        return BoundStatement(text=self.text, values=values)
