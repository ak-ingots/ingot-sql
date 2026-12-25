"""The references of the tables, and the space that keeps them within it."""

import typing as t
import unittest

from ingot_sql.sql.schema import (
    BoundSqlColumn,
    SqlColumn,
    SqlForeignKey,
    SqlShardedTable,
    SqlSpace,
    SqlTable,
    sql_foreign_key,
)


class Lines(SqlTable):
    """A key of two columns."""

    tbl_name = "lines"
    order_uid = SqlColumn("order_uid")
    position = SqlColumn("position")

    @t.override
    def get_pk(self) -> tuple[BoundSqlColumn, ...]:
        return (self.order_uid, self.position)


class Returns(SqlTable):
    tbl_name = "returns"
    order_uid = SqlColumn("order_uid")
    position = SqlColumn("position")

    @sql_foreign_key
    def fk_line(self) -> SqlForeignKey[Lines]:
        return SqlForeignKey(Lines, self.order_uid, self.position)


class LinesLog(SqlShardedTable):
    tbl_name = "lines_log"
    order_uid = SqlColumn("order_uid")
    position = SqlColumn("position")

    @sql_foreign_key
    def fk_line(self) -> SqlForeignKey[Lines]:
        return SqlForeignKey(Lines, self.order_uid, self.position)


class AppLines(Lines):
    note = SqlColumn("note")


class ForeignKeyTestCase(unittest.TestCase):
    def test_a_reference_gives_the_table_and_its_columns(self) -> None:
        returns = Returns()
        (key,) = returns.list_foreign_keys()
        self.assertIs(key.get_references(), Lines)
        self.assertEqual(key.get_columns(), (returns.order_uid, returns.position))

    def test_a_reference_follows_a_renamed_column(self) -> None:
        class AppReturns(Returns):
            position = SqlColumn("line_no")

        (key,) = AppReturns().list_foreign_keys()
        self.assertEqual(
            [c.get_name() for c in key.get_columns()], ["order_uid", "line_no"]
        )

    def test_a_reference_declared_again_without_the_mark_keeps_it(self) -> None:
        class AppReturns(Returns):
            @t.override
            def fk_line(self) -> SqlForeignKey[Lines]:
                return SqlForeignKey(Lines, self.position, self.order_uid)

        returns = AppReturns()
        (key,) = returns.list_foreign_keys()
        self.assertEqual(key.get_columns(), (returns.position, returns.order_uid))


class SpaceTestCase(unittest.TestCase):
    def test_a_table_replaced_by_its_subclass_is_still_referred_to(self) -> None:
        class Shop(SqlSpace):
            lines = AppLines()
            returns = Returns()
            log = LinesLog()

        self.assertIsInstance(Shop.lines, AppLines)

    def test_a_reference_to_a_table_not_of_the_space_is_refused(self) -> None:
        for table in (Returns(), LinesLog()):
            with self.subTest(table.tbl_name):
                with self.assertRaisesRegex(TypeError, "not a table of the space"):

                    class Shop(SqlSpace):
                        referring = table

    def test_a_reference_to_a_subclass_is_not_met_by_its_parent(self) -> None:
        class Notes(SqlTable):
            tbl_name = "notes"
            order_uid = SqlColumn("order_uid")
            position = SqlColumn("position")

            @sql_foreign_key
            def fk_line(self) -> SqlForeignKey[AppLines]:
                return SqlForeignKey(AppLines, self.order_uid, self.position)

        with self.assertRaisesRegex(TypeError, "not a table of the space"):

            class Shop(SqlSpace):
                lines = Lines()
                notes = Notes()

    def test_a_reference_not_of_the_whole_key_is_refused(self) -> None:
        class Orders(SqlTable):
            tbl_name = "orders"
            order_uid = SqlColumn("order_uid")

            @sql_foreign_key
            def fk_line(self) -> SqlForeignKey[Lines]:
                return SqlForeignKey(Lines, self.order_uid)

        with self.assertRaisesRegex(TypeError, "whole key"):

            class Shop(SqlSpace):
                lines = Lines()
                orders = Orders()

    def test_a_reference_of_no_columns_is_refused(self) -> None:
        class Keyless(SqlTable):
            tbl_name = "keyless"

            @sql_foreign_key
            def fk_keyless(self) -> "SqlForeignKey[Keyless]":
                return SqlForeignKey(Keyless)

        with self.assertRaisesRegex(TypeError, "whole key"):

            class Space(SqlSpace):
                keyless = Keyless()

    def test_the_tables_an_application_replaces_are_checked_with_the_rest(
        self,
    ) -> None:
        class Shop(SqlSpace):
            lines = Lines()
            returns = Returns()

        class WiderLines(Lines):
            part = SqlColumn("part")

            @t.override
            def get_pk(self) -> tuple[BoundSqlColumn, ...]:
                return (self.order_uid, self.position, self.part)

        class AppShop(Shop):
            returns = Returns()  # its reference is to an inherited table

        with self.assertRaisesRegex(TypeError, "whole key"):

            class WiderShop(Shop):
                lines = WiderLines()
