"""The template of a statement, of one dialect, :class:`BaseSqlTemplate`."""

__all__ = ("BaseSqlTemplate",)

import typing as t

from .data import BaseSqlName, SqlValue, Statement
from .errors import SqlStatementError


class BaseSqlTemplate[DialectType, RowType = tuple[t.Any, ...]]:
    """
    The base of the template of a backend, ``SqliteTemplate`` for one: ``{}``
    marks a param of :meth:`build`. ``DialectType`` is the marker
    of the dialect, ``RowType`` the type of a row of a query, both for mypy
    alone::

        adult = SqliteTemplate("age >= {}")
        names = SqliteTemplate[tuple[str]](
            "SELECT name FROM users WHERE {} AND name <> {}"
        )
        statement = names.build(adult.build(18), "bee")

    It reads no SQL, so it refuses, when made, what could change the place of
    a placeholder or add one of the driver, :attr:`FORBIDDEN`, a brace
    outside ``{}`` and a digit right after one: literals, quoted names,
    comments. A literal is a value, a name a :class:`BaseSqlName`.

    The text of a template is code of its author alone: give it from your own
    code, never from an f-string, the data of outside as params, names as
    ``BaseSqlName``. The check catches slips, not an f-string: mypy takes any
    ``str`` for a ``LiteralString``, pyright refuses one. Test each new
    template on a real database. The type of a row is a promise of the author
    too: the driver gives the types it gives.

    A backend gives :meth:`_get_placeholder` and :meth:`_quote_name`, and
    adds to :attr:`FORBIDDEN` what its driver reads.
    """

    FORBIDDEN: t.ClassVar[tuple[str, ...]] = ("'", '"', "`", "$", "--", "/*", "\0")

    __slots__ = ("_parts",)

    def __init__(self, text: t.LiteralString) -> None:
        """:raises SqlStatementError: the text holds what is refused."""
        # before the check: the error holds the template
        self._parts = tuple(text.split("{}"))
        for mark in (*self.FORBIDDEN, "{", "}"):
            if any(mark in part for part in self._parts):
                raise SqlStatementError.for_statement(f"{mark!r} in a template", self)
        # ``?1`` is a numbered placeholder of SQLite, and ``%s1`` is ``$11``
        # to PostgreSQL
        if any(part[:1].isdigit() for part in self._parts[1:]):
            raise SqlStatementError.for_statement("a digit right after {}", self)

    @t.override
    def __repr__(self) -> str:
        return f"{type(self).__qualname__}({'{}'.join(self._parts)!r})"

    @t.final
    def build(
        self, *params: "SqlValue | BaseSqlName | Statement[DialectType, t.Any]"
    ) -> Statement[DialectType, RowType]:
        """
        The statement of the template, a param for each ``{}``, in order: a
        value, bound by the driver; a :class:`BaseSqlName`, put into the text,
        quoted; a statement of the dialect, a fragment, its text between two
        spaces, its values in their place. The type of a value is not checked:
        the driver refuses what it cannot bind.

        :raises SqlStatementError: the params do not match the placeholders in
            number, a name holds what the driver cannot carry, or a table is of
            no shard.
        """
        if len(params) != len(self._parts) - 1:
            raise SqlStatementError.for_statement(
                "the params do not match the placeholders", self
            )
        text = [self._parts[0]]
        values: list[t.Any] = []
        for param, part in zip(params, self._parts[1:]):
            if isinstance(param, Statement):
                # the placeholders of the drivers are positional: no renumbering
                text.append(f" {param.text} ")
                values.extend(param.values)
            elif isinstance(param, BaseSqlName):
                name = param.get_name()
                # no identifier of a server holds one: told here, not by it
                if "\0" in name:
                    raise SqlStatementError.for_statement(
                        "a NUL character in a name", self
                    )
                text.append(self._quote_name(name))
            else:
                text.append(self._get_placeholder())
                values.append(param)
            text.append(part)
        return Statement("".join(text), tuple(values))

    def _get_placeholder(self) -> str:
        """The placeholder of the driver for a value."""
        raise NotImplementedError(f"{type(self).__qualname__}._get_placeholder")

    def _quote_name(self, name: str) -> str:
        """
        The name quoted, whatever is in it, as the driver reads it in the
        text too.

        :raises SqlStatementError: the driver cannot carry the name.
        """
        raise NotImplementedError(f"{type(self).__qualname__}._quote_name")
