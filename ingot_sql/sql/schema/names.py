"""The name of a table or a column, :class:`BaseSqlName`, put into a text."""

__all__ = ("BaseSqlName",)


class BaseSqlName:
    """
    A name of a table or a column, a table or a column of the schema among
    them, quoted by :meth:`~ingot_sql.sql.queries.BaseSqlQueriesUnit.quote_name`.
    """

    def get_name(self) -> str:
        """The name as it is, not quoted."""
        raise NotImplementedError(f"{type(self).__qualname__}.get_name")
