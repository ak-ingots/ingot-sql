"""A table and its columns, and a table of many shards."""

import typing as t
import unittest

from ingot_sql.sql import SqlStatementError
from ingot_sql.sql.schema import (
    BaseSqlName,
    BoundSqlColumn,
    SqlColumn,
    SqlShardedTable,
    SqlTable,
)

from ..dialects import Name


class Users(SqlTable):
    tbl_name = "users"
    uid = SqlColumn("uid")
    name = SqlColumn("name")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.uid,)


class AppUsers(Users):
    tbl_name = "app_users"
    name = SqlColumn("login")
    locale = SqlColumn("locale")


class Log(SqlShardedTable):
    tbl_name = "log"
    who = SqlColumn("who")


class AppLog(Log):
    tbl_name = "app_log"
    trace = SqlColumn("trace")


class ColumnTestCase(unittest.TestCase):
    def test_a_column_on_its_class_is_the_declared_one_and_no_name(self) -> None:
        self.assertIsInstance(Users.uid, SqlColumn)
        self.assertNotIsInstance(Users.uid, BaseSqlName)

    def test_a_column_on_a_table_is_read_only(self) -> None:
        users = Users()
        with self.assertRaises(AttributeError):
            users.name = users.uid  # type: ignore[assignment]

    def test_a_column_on_a_table_is_bound_to_it(self) -> None:
        users = Users()
        self.assertIs(users.name.get_table(), users)
        self.assertEqual(users.name.get_name(), "name")

    def test_a_column_is_bound_anew_and_equal_by_its_table_and_name(self) -> None:
        users = Users()
        # both alive: a hash of the address would differ
        first, second = users.name, users.name
        self.assertIsNot(first, second)
        self.assertEqual(len({first, second}), 1)
        self.assertNotEqual(users.name, users.uid)
        self.assertNotEqual(users.name, Users().name)
        self.assertNotEqual(users.name, Name("name"))


class TableTestCase(unittest.TestCase):
    def test_the_columns_are_listed_bound_in_the_order_declared(self) -> None:
        class Ordered(SqlTable):
            tbl_name = "ordered"
            c = SqlColumn("c")
            a = SqlColumn("a")
            b = SqlColumn("b")

        table = Ordered()
        self.assertEqual(list(table.list_columns()), [table.c, table.a, table.b])

    def test_a_table_has_no_columns_key_nor_references_by_default(self) -> None:
        class Empty(SqlTable):
            tbl_name = "empty"

        table = Empty()
        self.assertEqual(list(table.list_columns()), [])
        self.assertEqual(table.get_pk(), ())
        self.assertEqual(list(table.list_foreign_keys()), [])

    def test_a_column_of_the_prefix_of_the_table_is_refused(self) -> None:
        for parent in (SqlTable, Users):
            with self.subTest(parent.__name__), self.assertRaises(TypeError):
                type("Prefixed", (parent,), {"tbl_extra": SqlColumn("extra")})

    def test_a_subclass_renames_and_adds_in_the_order_of_its_parent(self) -> None:
        users = AppUsers()
        self.assertEqual(users.get_name(), "app_users")
        self.assertEqual(
            [c.get_name() for c in users.list_columns()], ["uid", "login", "locale"]
        )
        self.assertEqual(users.get_pk(), (users.uid,))


class ShardedTableTestCase(unittest.TestCase):
    def test_a_shard_is_a_table_of_the_same_class_named_by_its_key(self) -> None:
        shard = AppLog().get_shard("202612")
        self.assertIs(type(shard), AppLog)
        self.assertEqual(shard.get_name(), "app_log_202612")
        self.assertEqual(list(shard.list_columns()), [shard.who, shard.trace])

    def test_a_shard_of_a_shard_is_named_by_its_key_alone(self) -> None:
        self.assertEqual(Log().get_shard("1").get_shard("2").get_name(), "log_2")

    def test_the_columns_of_two_shards_are_not_equal(self) -> None:
        log = Log()
        for other in ("2", "1"):
            with self.subTest(other):
                self.assertNotEqual(log.get_shard("1").who, log.get_shard(other).who)

    def test_an_empty_key_is_no_shard(self) -> None:
        with self.assertRaises(SqlStatementError):
            Log().get_shard("").get_name()

    def test_a_table_of_no_shard_is_no_name(self) -> None:
        log = Log()
        log.get_shard("1")
        with self.assertRaisesRegex(SqlStatementError, "log") as caught:
            log.get_name()
        self.assertIs(caught.exception.sql, log)
