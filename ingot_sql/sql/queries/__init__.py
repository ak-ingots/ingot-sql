"""
The queries of a dialect, ``db.queries`` of a database: the templates of its backend,
no database needed.
"""

__all__ = ("BaseSqlQueriesUnit",)

import typing as t

from ingots.puer import Unit

from ..template import BaseSqlTemplate


class BaseSqlQueriesUnit[DialectType](Unit):
    """
    The queries of a dialect, ``DialectType`` its marker: a backend gives the
    template of its own by :meth:`create_template`::

        class SqliteQueriesUnit(BaseSqlQueriesUnit[Sqlite]):
            @t.override
            def create_template(self, text: t.LiteralString) -> SqliteTemplate[t.Any]:
                return SqliteTemplate(text)
    """

    def create_template(
        self, text: t.LiteralString
    ) -> BaseSqlTemplate[DialectType, t.Any]:
        """
        A template of the backend, for code written for any dialect. The row
        is named by the annotation::

            names: BaseSqlTemplate[DialectType, tuple[str]]
            names = db.queries.create_template("SELECT name FROM users")

        Each call makes one: keep those to be used again.

        :raises SqlStatementError: the text holds what the backend refuses.
        """
        raise NotImplementedError(f"{type(self).__qualname__}.create_template")
