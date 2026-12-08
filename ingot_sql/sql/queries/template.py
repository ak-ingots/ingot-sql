"""
The builder of a template: a :class:`~ingot_sql.sql.Sql` read as its dialect
reads it. Each text of the template and its fragments is read first, for its
own placeholders, its comments giving way to spaces unless kept; then the
whole statement once more, so that nothing means there what it did not mean
in its own text.
"""

__all__ = ("SqlTemplateBuilder",)

import re
import typing as t

from ..data import Sql, SqlName, Statement
from ..errors import SqlStatementError
from .base import BaseSqlBuilder
from .data import SqlQuote, SqlSyntax
from .scanner import SqlToken, scan

if t.TYPE_CHECKING:
    from ingot_sql.project import SqlProject

# what a name of SQL is made of: any character out of ASCII too
_NAME_CHAR: t.Final = r"[0-9A-Za-z_$\x80-\U0010ffff]"
# the same but U+FEFF, which SQLite reads as a space where a token starts: a
# ``$`` after it starts a placeholder
_NAME_BEFORE: t.Final = r"[0-9A-Za-z_$\x80-\ufefe\uff00-\U0010ffff]"
# stands for a placeholder while the whole statement is read
_HOLE: t.Final = "\x00"
# what a placeholder may not touch: ``?1`` is another one, ``a$1`` a name
_GLUED: t.Final = re.compile(f"{_NAME_CHAR}|{_HOLE}")
# code of MySQL and of MariaDB in a comment: never sent, for the server ends
# it elsewhere than the first ``*/``, where a value would get out of a quote
_CODE_OPENING: t.Final = re.compile(r"/\*M?!")
_HINT_OPENING: t.Final = "/*+"


class SqlTemplateBuilder[DialectType](BaseSqlBuilder[DialectType]):
    """
    The statement of a template: ``{}`` bound, a ``Sql`` among the values put
    in its place as a fragment, a ``SqlName`` quoted. A literal and a quoted
    name pass as written; ``{{`` and ``}}`` outside them and the comments are
    the braces themselves. The other builders render through it.

    A space takes the place of a comment, and an optimizer hint, ``/*+``, is
    refused. ``SQL_KEEP_COMMENTS``, or :meth:`_is_keeping_comments` for one
    builder, keeps them as written, braces and all. A comment of code,
    ``/*!`` or ``/*M!``, is left out always.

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

    project: "SqlProject"

    def build[RowType](self, sql: Sql[RowType]) -> Statement[DialectType, RowType]:
        """
        :raises SqlStatementError: the template is unfit: its values do not
            match its placeholders, a brace is alone, a quote or a comment
            is not closed, a NUL character is in a text or a name, a hint
            would be dropped with the comments, the driver would read a
            placeholder the builder did not put, or a fragment would change
            the text around it.
        """
        try:
            # asked of each statement: a project without the config fails at
            # its first one, not at the first with a comment
            draft = _Draft(self._is_keeping_comments())
            self._read(sql, draft)
            self._check_whole(draft)
            text = self._join(draft)
        except ValueError as error:
            raise SqlStatementError.for_statement(str(error), sql) from error
        return Statement(text, tuple(draft.values))

    def _is_keeping_comments(self) -> bool:
        """Whether the comments of a template reach the driver."""
        return self.project.settings.configs.SQL_KEEP_COMMENTS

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
        _check_nul(text)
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
            elif kind is SqlToken.COMMENT:
                self._read_comment(token, draft)
            elif token == "{}":
                self._read_value(next(values), draft)
            else:
                draft.add_text(token[0])
            done = end
        draft.add_text(text[done:])

    def _read_comment(self, comment: str, draft: _Draft) -> None:
        if draft.is_keeping_comments and not _CODE_OPENING.match(comment):
            draft.add_opaque(comment)
            return
        if comment.startswith(_HINT_OPENING):
            raise ValueError(
                "a hint in a comment would be dropped: SQL_KEEP_COMMENTS keeps it"
            )
        # a space, not nothing: the texts around stay apart
        draft.add_text(" ")

    def _read_value(self, value: t.Any, draft: _Draft) -> None:
        if isinstance(value, Sql):
            self._read(value, draft)
        elif isinstance(value, SqlName):
            _check_nul(value.name)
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
            if kind in (SqlToken.OPAQUE, SqlToken.COMMENT):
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


def _check_nul(text: str) -> None:
    # libpq ends a statement at it: the server would run the text cut short
    if _HOLE in text:
        raise ValueError("a NUL character in a template or a name")


class _Draft:
    """A statement being built: the texts between its placeholders."""

    def __init__(self, is_keeping_comments: bool) -> None:
        self.is_keeping_comments = is_keeping_comments
        self.chunks: list[list[str]] = [[]]
        self.values: list[t.Any] = []
        self.holes: list[int] = []
        # where each literal, quoted name and comment kept is meant to be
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
