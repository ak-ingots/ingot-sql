"""The syntax of a dialect, as far as a template builder needs to read it."""

__all__ = ("SqlQuote", "SqlSyntax")

import dataclasses


@dataclasses.dataclass(frozen=True)
class SqlQuote:
    """
    A literal or a quoted name: ``opening``, a regular expression, then
    anything up to ``closing``.

    ``closing`` is a template of ``re.Match.expand``, where ``\\g<0>`` is
    what opened, as ``$tag$`` closes; the groups of ``opening`` are not to be
    referred to. An opening that may be the end of a name, ``E'``, looks
    behind for it. ``is_doubled``: the closing written twice is a character
    of the quote. ``has_backslash``: a
    backslash takes the character after it.
    """

    opening: str
    closing: str
    is_doubled: bool = True
    has_backslash: bool = False


@dataclasses.dataclass(frozen=True)
class SqlSyntax:
    """
    What a dialect reads apart from the plain text, where ``{}`` is a
    placeholder: its quotes, its comments, ``/* */`` in every dialect, and
    the placeholders of its driver.

    :param quotes: the first whose opening matches is taken.
    :param line_comment: a regular expression of what starts a comment to
        the end of the line.
    :param placeholders: a regular expression of what the driver or its
        server would take for a placeholder in the plain text, refused there.
        A ``%s`` is not one of them: ``_escape_literal`` sees to it. None
        for a driver reading none but its own.
    :param line_end: a regular expression of what ends a line comment.
    :param has_nested_comments: a ``/*`` inside ``/* */`` opens one more.
    """

    quotes: tuple[SqlQuote, ...]
    line_comment: str
    placeholders: str | None = None
    line_end: str = r"\n"
    has_nested_comments: bool = False
