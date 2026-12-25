"""
The queries of a dialect, ``db.queries`` of a database: what the author of a
text needs of its dialect, no database needed.
"""

__all__ = ("BaseSqlQueriesUnit",)

import typing as t
from collections.abc import Iterator

from ingots.puer import Unit

from ..errors import SqlStatementError
from ..schema import BaseSqlName


class BaseSqlQueriesUnit[DialectType](Unit):
    """
    The queries of a dialect, ``DialectType`` its marker for mypy: the marks of
    the values and the names as the dialect writes them. A backend gives
    :meth:`_generate_placeholders` and :meth:`_quote_name`, and adds to
    :attr:`FORBIDDEN_IN_NAMES` what its driver cannot carry::

        class SqliteQueriesUnit(BaseSqlQueriesUnit[Sqlite]):
            @t.override
            def _generate_placeholders(self) -> Iterator[str]:
                return itertools.repeat("?")

            @t.override
            def _quote_name(self, name: str) -> str:
                return '"' + name.replace('"', '""') + '"'
    """

    # libpq ends a statement at a NUL; a backend adds what its driver reads
    FORBIDDEN_IN_NAMES: t.ClassVar[tuple[str, ...]] = ("\0",)

    @t.final
    def generate_placeholders(self) -> Iterator[str]:
        """
        The marks of the values of one text, in their order, never put in
        quotes: ``next()`` gives the mark of the next value,
        ``itertools.islice(marks, n)`` those of an ``IN``. Without end: take
        as many as there are values. Each call gives a new one, so that the
        marks of a driver that numbers them, ``$1``, ``$2``, start at the
        first in each text; the pieces of one text take theirs from one.
        """
        return self._generate_placeholders()

    @t.final
    def quote_name(self, name: BaseSqlName) -> str:
        """
        The name as it goes into a text, whatever is in it.

        :raises SqlStatementError: the name holds what the driver cannot
            carry, :attr:`FORBIDDEN_IN_NAMES`.
        """
        text = name.get_name()
        for mark in self.FORBIDDEN_IN_NAMES:
            if mark in text:
                raise SqlStatementError.for_name(f"{mark!r} in a name", name)
        return self._quote_name(text)

    def _generate_placeholders(self) -> Iterator[str]:
        """A new iterator, without end, from the mark of the first value."""
        raise NotImplementedError(f"{type(self).__qualname__}._generate_placeholders")

    def _quote_name(self, name: str) -> str:
        """The name quoted as the driver reads it in the text, whatever is in it."""
        raise NotImplementedError(f"{type(self).__qualname__}._quote_name")
