"""
A table: its name and its columns, :class:`SqlTable`, and many of one shape,
:class:`SqlShardedTable`.
"""

__all__ = ("SqlShardedTable", "SqlTable")

import typing as t
from collections.abc import Iterator

from ..data import BaseSqlName
from ..errors import SqlStatementError
from .columns import BoundSqlColumn, SqlColumn
from .foreign_keys import SqlForeignKey


class SqlTable(BaseSqlName):
    """
    A table as the database has it: ``tbl_name`` and its columns, a class
    attribute each; its key, :meth:`get_pk`; its references, methods marked by
    :func:`~ingot_sql.sql.schema.sql_foreign_key`. A subclass extends or
    renames it. The attributes starting with ``tbl_`` are the table's, never a
    column's.
    """

    tbl_name: t.ClassVar[str]
    _tbl_columns: t.ClassVar[tuple[SqlColumn, ...]] = ()
    _tbl_foreign_keys: t.ClassVar[tuple[str, ...]] = ()

    @t.override
    @classmethod
    def __init_subclass__(cls, **kwargs: t.Any) -> None:
        """:raises TypeError: a column of the prefix ``tbl_``."""
        super().__init_subclass__(**kwargs)
        cls._tbl_columns = _collect_columns(cls)
        cls._tbl_foreign_keys = _collect_foreign_keys(cls)

    @t.override
    def get_name(self) -> str:
        return self.tbl_name

    def list_columns(self) -> Iterator[BoundSqlColumn]:
        """The columns of the table, bound, in the order of their declaration."""
        for column in self._tbl_columns:
            yield column.__get__(self, type(self))

    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        """The columns of the key, in its order; empty for a table without one."""
        return ()

    def list_foreign_keys(self) -> Iterator[SqlForeignKey[t.Any]]:
        """The references of the marked methods."""
        for name in self._tbl_foreign_keys:
            yield getattr(self, name)()


def _collect_columns(cls: type[SqlTable]) -> tuple[SqlColumn, ...]:
    """
    The columns the class declares and inherits, checked.

    :raises TypeError: as :meth:`SqlTable.__init_subclass__` tells.
    """
    # a column declared again keeps the place of its parent's
    attrs: dict[str, object] = {}
    for base in reversed(cls.__mro__):
        attrs.update(vars(base))
    columns = {k: v for k, v in attrs.items() if isinstance(v, SqlColumn)}
    for name in columns:
        if name.startswith("tbl_"):
            raise TypeError(f"{cls.__qualname__}.{name}: tbl_ is of the table")
    return tuple(columns.values())


def _collect_foreign_keys(cls: type[SqlTable]) -> tuple[str, ...]:
    """The names of the marked methods the class declares and inherits."""
    # through the bases: a method declared again keeps the mark of its parent
    marked = {
        name: None
        for base in reversed(cls.__mro__)
        for name, value in vars(base).items()
        if getattr(value, "tbl_foreign_key", False)
    }
    return tuple(marked)


class SqlShardedTable(SqlTable):
    """
    Many tables of one shape, a shard each, named ``tbl_name``, ``_``, its
    key. The table of a space, of no shard, tells the shape and is no name
    itself. Which shards there are is of the storage, not of the schema.
    """

    def __init__(self, shard: str | None = None) -> None:
        self._shard = shard

    @t.override
    def get_name(self) -> str:
        """:raises SqlStatementError: the table is of no shard."""
        if self._shard is None:
            raise SqlStatementError.for_table(f"{self.tbl_name}: of no shard", self)
        return f"{self.tbl_name}_{self._shard}"

    @t.final
    def get_shard(self, key: str) -> t.Self:
        """
        The table of a shard, of the same class. A new one each call, its
        columns not equal to another's: keep it through a query.
        """
        return type(self)(key)
