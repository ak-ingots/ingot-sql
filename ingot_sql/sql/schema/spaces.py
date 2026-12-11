"""A space: the tables of one addon, :class:`SqlSpace`."""

__all__ = ("SqlSpace",)

import typing as t

from ingots.puer import Entity

from .tables import SqlTable


class SqlSpace(Entity):
    """
    A logically indivisible block of tables, those of one addon, a plain
    attribute each. A reference of one of them is to one of them, or to the
    class one of them replaces, by its whole key. An application replaces a
    table in a subclass.
    """

    @t.override
    @classmethod
    def __init_subclass__(cls, **kwargs: t.Any) -> None:
        """
        :raises TypeError: a reference to a table that is not of the space, or
            not by its whole key.
        """
        super().__init_subclass__(**kwargs)
        _check_references(cls)


def _check_references(cls: type[SqlSpace]) -> None:
    """:raises TypeError: as :meth:`SqlSpace.__init_subclass__` tells."""
    tables = [
        value
        for name in dir(cls)
        if isinstance(value := getattr(cls, name, None), SqlTable)
    ]
    for table in tables:
        for key in table.list_foreign_keys():
            references = key.get_references()
            referred = [o for o in tables if isinstance(o, references)]
            if not referred:
                raise TypeError(
                    f"{cls.__qualname__}: {table.tbl_name} refers to "
                    f"{references.__qualname__}, not a table of the space"
                )
            columns = key.get_columns()
            if not columns or len(columns) != len(referred[0].get_pk()):
                raise TypeError(
                    f"{cls.__qualname__}: {table.tbl_name} does not refer to the "
                    f"whole key of {referred[0].tbl_name}"
                )
