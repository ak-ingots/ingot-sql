"""The state machine reading SQL by the syntax of a dialect."""

__all__ = ("SqlToken", "scan")

import enum
import functools
import re
from collections.abc import Iterator

from .data import SqlQuote, SqlSyntax


class SqlToken(enum.Enum):
    """What :func:`scan` tells apart from the plain text."""

    OPAQUE = enum.auto()  # a literal or a quoted name, whole
    COMMENT = enum.auto()  # whole, the end of a line comment left out
    BRACE = enum.auto()  # ``{}``, ``{{``, ``}}``, or a lone brace
    PLACEHOLDER = enum.auto()  # what the driver would take for one


def scan(text: str, syntax: SqlSyntax) -> Iterator[tuple[SqlToken, int, int]]:
    """
    The tokens of a text and where each starts and ends, in their order; what
    is between them is plain text.

    :raises ValueError: a quote or a ``/* */`` is not closed.
    """
    pattern = _compile_openings(syntax)
    position = 0
    while match := pattern.search(text, position):
        kind = match.lastgroup
        assert kind is not None
        position = match.end()
        if kind == "brace":
            token = SqlToken.BRACE
        elif kind == "placeholder":
            token = SqlToken.PLACEHOLDER
        elif kind == "block":
            token = SqlToken.COMMENT
            position = _find_comment_end(text, position, syntax)
        elif kind == "line":
            token = SqlToken.COMMENT
            end = re.compile(syntax.line_end).search(text, position)
            position = len(text) if end is None else end.start()
        else:
            token = SqlToken.OPAQUE
            quote = syntax.quotes[int(kind.removeprefix("quote"))]
            position = _find_quote_end(text, position, quote, match)
        yield token, match.start(), position


@functools.cache
def _compile_openings(syntax: SqlSyntax) -> re.Pattern[str]:
    """Where the plain text may end: what the scanner jumps to."""
    alternatives = [
        f"(?P<quote{number}>{quote.opening})"
        for number, quote in enumerate(syntax.quotes)
    ]
    alternatives += [
        r"(?P<block>/\*)",
        f"(?P<line>{syntax.line_comment})",
        r"(?P<brace>\{\}|\{\{|\}\}|[{}])",
    ]
    if syntax.placeholders is not None:
        alternatives.append(f"(?P<placeholder>{syntax.placeholders})")
    return re.compile("|".join(alternatives))


def _find_quote_end(
    text: str, position: int, quote: SqlQuote, opening: re.Match[str]
) -> int:
    closing = opening.expand(quote.closing)
    alternatives = [re.escape(closing)]
    if quote.is_doubled:
        alternatives.insert(0, re.escape(closing * 2))
    if quote.has_backslash:
        alternatives.insert(0, r"\\(?s:.)")
    for match in re.compile("|".join(alternatives)).finditer(text, position):
        if match[0] == closing:
            return match.end()
    raise ValueError("a quote not closed")


def _find_comment_end(text: str, position: int, syntax: SqlSyntax) -> int:
    marks = r"/\*|\*/" if syntax.has_nested_comments else r"\*/"
    depth = 1
    for match in re.compile(marks).finditer(text, position):
        depth += 1 if match[0] == "/*" else -1
        if not depth:
            return match.end()
    raise ValueError("a comment not closed")
