"""
The builder of a template: a :class:`~ingot_sql.sql.Sql` read as its dialect
reads it. Each text of the template and its fragments is read first, for its
own placeholders; then the whole statement once more, so that nothing means
there what it did not mean in its own text.
"""

__all__ = ("SqlTemplateBuilder",)

import re
import typing as t

from ..data import Sql, SqlName, Statement
from ..errors import SqlStatementError
from .base import BaseSqlBuilder
from .data import SqlQuote, SqlSyntax
from .scanner import SqlToken, scan

# what a name of SQL is made of: any character out of ASCII too
_NAME_CHAR: t.Final = r"[0-9A-Za-z_$\x80-\U0010ffff]"
# the same but U+FEFF, which SQLite reads as a space where a token starts: a
# ``$`` after it starts a placeholder
_NAME_BEFORE: t.Final = r"[0-9A-Za-z_$\x80-\ufefe\uff00-\U0010ffff]"
# stands for a placeholder while the whole statement is read
_HOLE: t.Final = "\x00"
# what a placeholder may not touch: ``?1`` is another one, ``a$1`` a name
_GLUED: t.Final = re.compile(f"{_NAME_CHAR}|{_HOLE}")


class SqlTemplateBuilder[DialectType](BaseSqlBuilder[DialectType]):
    """
    The statement of a template: ``{}`` bound, a ``Sql`` among the values put
    in its place as a fragment, a ``SqlName`` quoted. A literal, a quoted
    name and a comment pass as written; ``{{`` and ``}}`` outside them are
    the braces themselves. The other builders render through it.

    By default the dialect of SQLite. Another one tells its :attr:`SYNTAX`
    and overrides :meth:`_get_placeholder`, :meth:`_quote_name` and
    :meth:`_escape_literal`.
    """

    SYNTAX: t.ClassVar[SqlSyntax] = SqlSyntax(
        quotes=(
            SqlQuote("'", "'"),
            SqlQuote('"', '"'),
            SqlQuote("`", "`"),
            SqlQuote(r"\[", "]", is_doubled=False),
        ),
        line_comment="--",
        # ``?``, ``?1``, ``:a``, ``@a``, ``#a``, ``$a``; a ``$`` inside a
        # name is a character of it
        placeholders=(
            rf"\?|[:@#](?={_NAME_CHAR})|(?<!{_NAME_BEFORE})\$(?={_NAME_CHAR}|::)"
        ),
    )

    def build[RowType](self, sql: Sql[RowType]) -> Statement[DialectType, RowType]:
        """
        :raises SqlStatementError: the template is unfit: its values do not
            match its placeholders, a brace is alone, a quote or a comment is
            not closed, the driver would read a placeholder the builder did
            not put, or a fragment would change the text around it.
        """
        draft = _Draft()
        try:
            self._read(sql, draft)
            self._check_whole(draft)
            text = self._join(draft)
        except ValueError as error:
            raise SqlStatementError.for_statement(str(error), sql) from error
        return Statement(text, tuple(draft.values))

    def _get_placeholder(self, number: int) -> str:
        """The placeholder of the driver for the value of this number, from 1."""
        return "?"

    def _quote_name(self, name: str) -> str:
        """The name quoted, one quote of :attr:`SYNTAX` whatever is in it."""
        return '"' + name.replace('"', '""') + '"'

    def _escape_literal(self, text: str) -> str:
        """
        The text between two placeholders, whole, as the driver reads it: as
        it is by default; a driver of ``%s`` reads a ``%`` of its own as
        ``%%``.

        :raises ValueError: the text holds what the driver cannot carry.
        """
        return text

    def _read(self, sql: Sql[t.Any], draft: _Draft) -> None:
        text = sql.text
        tokens = [
            token
            for token in scan(text, self.SYNTAX)
            if token[0] is not SqlToken.PLACEHOLDER
        ]
        braces = [
            text[start:end] for kind, start, end in tokens if kind is SqlToken.BRACE
        ]
        if "{" in braces or "}" in braces:
            raise ValueError("a brace is {{ or }}, a placeholder {} alone")
        if braces.count("{}") != len(sql.values):
            raise ValueError("the values do not match the placeholders")
        values = iter(sql.values)
        done = 0
        for kind, start, end in tokens:
            draft.add_text(text[done:start])
            token = text[start:end]
            if kind is SqlToken.OPAQUE:
                draft.add_opaque(token)
            elif token == "{}":
                self._read_value(next(values), draft)
            else:
                draft.add_text(token[0])
            done = end
        draft.add_text(text[done:])

    def _read_value(self, value: t.Any, draft: _Draft) -> None:
        if isinstance(value, Sql):
            self._read(value, draft)
        elif isinstance(value, SqlName):
            draft.add_opaque(self._quote_name(value.name))
        else:
            draft.add_value(value)

    def _check_whole(self, draft: _Draft) -> None:
        # texts put side by side may make a comment, a quote or a placeholder
        # that none of them holds, or lose one in a comment of a line
        whole = _HOLE.join("".join(chunk) for chunk in draft.chunks)
        opaque: list[tuple[int, int]] = []
        for kind, start, end in scan(whole, self.SYNTAX):
            if kind is SqlToken.PLACEHOLDER:
                raise ValueError("a placeholder not of the builder in the text")
            if kind is SqlToken.OPAQUE:
                opaque.append((start, end))
        if opaque != draft.opaque:
            raise ValueError("a quote or a comment changed where texts meet")
        for hole in draft.holes:
            if _GLUED.match(whole[max(hole - 1, 0) : hole]) or _GLUED.match(
                whole[hole + 1 : hole + 2]
            ):
                raise ValueError("a placeholder against a name or a number")

    def _join(self, draft: _Draft) -> str:
        # whole chunks: a ``%s`` may be made of two fragments
        parts = [self._escape_literal("".join(draft.chunks[0]))]
        for number, chunk in enumerate(draft.chunks[1:], 1):
            parts.append(self._get_placeholder(number))
            parts.append(self._escape_literal("".join(chunk)))
        return "".join(parts)


class _Draft:
    """A statement being built: the texts between its placeholders."""

    def __init__(self) -> None:
        self.chunks: list[list[str]] = [[]]
        self.values: list[t.Any] = []
        self.holes: list[int] = []
        # where each literal, quoted name and comment is meant to be
        self.opaque: list[tuple[int, int]] = []
        self._size = 0

    def add_text(self, text: str) -> None:
        self.chunks[-1].append(text)
        self._size += len(text)

    def add_opaque(self, text: str) -> None:
        self.opaque.append((self._size, self._size + len(text)))
        self.add_text(text)

    def add_value(self, value: t.Any) -> None:
        self.values.append(value)
        self.holes.append(self._size)
        self.chunks.append([])
        self._size += len(_HOLE)
