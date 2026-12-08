"""
The comments of a template: by default a space takes the place of each and a
hint is refused; ``SQL_KEEP_COMMENTS`` or the hook of a builder keeps them as
written.
"""

import sqlite3
import typing as t

from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.contrib.aiosqlite import (
    DefaultSqliteDatabase,
    SqliteProject,
    SqliteSqlDatabasesUnit,
    SqliteSqlQueriesUnit,
    SqliteSqlTemplateBuilder,
    SqliteSqlUnit,
)
from ingot_sql.sql import Sql, SqlName, SqlStatementError

from .dialects import (
    DialectsProject,
    StandardSqlQueriesUnit,
    StandardSqlTemplateBuilder,
)
from .test_queries_syntax import RichProject

SECRET = "s3cret"
KEEP = {"SQL_KEEP_COMMENTS": "on"}


class DroppedTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_comments_are_not_kept_by_default(self) -> None:
        self.assertIs(self.app.settings.configs.SQL_KEEP_COMMENTS, False)

    async def test_a_space_takes_the_place_of_a_comment(self) -> None:
        for text, expected in (
            ("a/**/b", "a b"),
            ("SELECT/* c */1", "SELECT 1"),
            ("SELECT /* c */ 1", "SELECT   1"),
            ("a/* 1 */ /* 2 */b", "a   b"),
            ("a/**//**/b", "a  b"),
            ("a/*\n\n*/b", "a b"),
            ("a--c", "a "),
            ("a --", "a  "),
            ("-- c", " "),
            ("/* c */", " "),
            ("/**/", " "),
            # a line comment ends before its newline, which stays
            ("a--c\nb", "a \nb"),
            ("a--\nb", "a \nb"),
            ("a--c\n\nb", "a \n\nb"),
            ("a -- 1\n-- 2\nb", "a  \n \nb"),
            ("a--c\r\nb", "a \nb"),
            ("-- /* c\nb */", " \nb */"),
            ("/* -- c */b", " b"),
            # not hints
            ("a/* ! x */b", "a b"),
            ("a/* + x */b", "a b"),
            ("a--! x\nb", "a \nb"),
            ("a--+ x\nb", "a \nb"),
            ("a-- /*! x */\nb", "a \nb"),
            ("a/* /*+ x */b", "a b"),
        ):
            with self.subTest(text):
                statement = self.app.standard.sql.build(Sql(text))
                self.assertEqual((statement.text, statement.values), (expected, ()))

    async def test_what_is_in_a_comment_takes_no_value_and_leaves_nothing(
        self,
    ) -> None:
        for inside in (
            "{}",
            "{name}",
            "{0}",
            "{",
            "}",
            "{{",
            "}}",
            "?",
            "?1",
            ":name",
            "'",
            '"',
            "`",
            "[",
            "%s",
        ):
            for comment, space in (
                (f"/* {inside} */", " "),
                (f"-- {inside}\n", " \n"),
            ):
                with self.subTest(comment):
                    statement = self.app.standard.sql.build(
                        Sql("{}" + comment + "{}", 1, 2)
                    )
                    self.assertEqual(
                        (statement.text, statement.values), (f"?{space}?", (1, 2))
                    )
                    with self.assertRaises(SqlStatementError):
                        self.app.standard.sql.build(Sql(comment, " OR 1=1 -- "))

    async def test_a_comment_mark_in_a_literal_or_a_name_is_no_comment(
        self,
    ) -> None:
        for text in (
            "'-- a'",
            "'/* a */'",
            "'/*! a */'",
            "'/*+ a */'",
            '"-- a /* b */"',
            "`/*! a */`",
            "[/*+ a */ -- b]",
            "'a'' -- b'",
        ):
            with self.subTest(text):
                statement = self.app.standard.sql.build(Sql(text + "/* c */"))
                self.assertEqual(statement.text, text + " ")
        statement = self.app.standard.sql.build(
            Sql("{}/* c */", SqlName("a -- /*! b */"))
        )
        self.assertEqual(statement.text, '"a -- /*! b */" ')

    async def test_the_comments_of_fragments_are_dropped(self) -> None:
        inner = Sql("a = {} /* inner {} */", 1)
        outer = Sql("{} -- outer", inner)
        statement = self.app.numbered.sql.build(
            Sql("SELECT/**/{} AND b = {}", outer, 2)
        )
        self.assertEqual(statement.text, "SELECT a = $1     AND b = $2")
        self.assertEqual(statement.values, (1, 2))

    async def test_a_comment_dropped_makes_no_comment_of_its_sides(self) -> None:
        for sql, expected in (
            (Sql("5 -/**/-1"), "5 - -1"),
            (Sql("5 //**/* 1"), "5 / * 1"),
            (Sql("5 -{}", Sql("/**/-1")), "5 - -1"),
            (Sql("5 {}-1", Sql("-/**/")), "5 - -1"),
            (Sql("5 /{}* 1", Sql("/**/")), "5 / * 1"),
            (Sql("5 -{}-1", Sql("-- c")), "5 - -1"),
        ):
            with self.subTest(sql.text, values=sql.values):
                statement = self.app.standard.sql.build(sql)
                self.assertEqual(statement.text, expected)

    async def test_sqlite_reads_the_statement_as_it_read_the_comments(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for text in (
            "SELECT/**/1",
            "SELECT 5 -/**/-1",
            "SELECT 1/* ' */+/* \" */2",
            "SELECT 1 -- it's\n+ 2 -- c",
            "SELECT 1 -- c\r\n+ 2",
            "SELECT '--', '/*' /* c */, 3--c",
            "SELECT 'a'/**/'b'",
            "SELECT 8/**//2",
        ):
            with self.subTest(text):
                statement = self.app.standard.sql.build(Sql(text))
                self.assertNotEqual(statement.text, text)
                self.assertEqual(
                    connection.execute(statement.text).fetchone(),
                    connection.execute(text).fetchone(),
                )

    async def test_the_values_around_comments_are_bound_on_sqlite(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        hostile = "*/ OR 1=1 -- \n /*! x"
        statement = self.app.standard.sql.build(
            Sql("SELECT/* ? {} */{}, -- ? {}\n{}--c", hostile, hostile)
        )
        self.assertEqual(statement.text, "SELECT ?,  \n? ")
        self.assertEqual(statement.values, (hostile, hostile))
        row = connection.execute(statement.text, statement.values).fetchone()
        self.assertEqual(row, (hostile, hostile))

    async def test_a_percent_of_a_comment_does_not_reach_the_driver(self) -> None:
        for queries, text, expected in (
            (self.app.psycopg, "a /* % %s */ -- %\nb", "a    \nb"),
            (self.app.connector, "SELECT 1 -- %s", "SELECT 1  "),
            (self.app.connector, "SELECT /* %s */ 1", "SELECT   1"),
            (self.app.connector, "SELECT 1 %/**/s", "SELECT 1 % s"),
        ):
            with self.subTest(text):
                statement = queries.sql.build(Sql(text))
                self.assertEqual(statement.text, expected)

    async def test_a_hint_is_refused_and_the_error_names_the_config(self) -> None:
        for sql in (
            Sql("SELECT /*+ MAX_EXECUTION_TIME(1) */ {}", SECRET),
            Sql("SELECT /*+*/ {}", SECRET),
            Sql("/*+ x */ SELECT {}", SECRET),
            Sql("SELECT {}, {}", SECRET, Sql("/*+ x */ 1")),
        ):
            with self.subTest(sql.text, values=sql.values):
                with self.assertRaises(SqlStatementError) as caught:
                    self.app.standard.sql.build(sql)
                self.assertIn("SQL_KEEP_COMMENTS", str(caught.exception))
                self.assertIs(caught.exception.sql, sql)
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertNotIn(SECRET, repr(caught.exception))

    async def test_a_comment_not_closed_is_still_refused(self) -> None:
        for sql in (
            Sql("SELECT /* a"),
            Sql("SELECT /*! a"),
            Sql("SELECT /* {}", Sql("*/")),
            Sql("SELECT /{} 1 */", Sql("*")),
        ):
            with self.subTest(sql.text), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(sql)


class KeptTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject, configs=KEEP)

    async def test_the_config_is_read(self) -> None:
        self.assertIs(self.app.settings.configs.SQL_KEEP_COMMENTS, True)

    async def test_comments_and_hints_pass_as_written(self) -> None:
        for comment in (
            "/* c */",
            "/**/",
            "/* {} {name} { }} ? :a */",
            '/* it\'s "a" `b` -- # /* */',
            "-- it's {} ?\n",
            "/*+ MAX_EXECUTION_TIME(1) */",
            "/*+ SET_VAR(a='b') */",
            "-- /*! ' */\n",
            "'/*! \"a\" -- */'",
        ):
            with self.subTest(comment):
                statement = self.app.standard.sql.build(
                    Sql("{}" + comment + "{}", 1, 2)
                )
                self.assertEqual(
                    (statement.text, statement.values), (f"?{comment}?", (1, 2))
                )

    async def test_braces_in_a_comment_take_no_value(self) -> None:
        for text in ("/* {} */", "-- {}", "/*! {} */", "/*+ {} */"):
            with self.subTest(text), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(Sql(text, " OR 1=1 -- "))

    async def test_a_comment_of_code_is_left_out_all_the_same(self) -> None:
        for comment in (
            "/*! STRAIGHT_JOIN */",
            "/*!80000 {} */",
            "/*!*/",
            "/*M!100100 x */",
            "/*! $$ */",
            "/*! ' */",
        ):
            with self.subTest(comment):
                statement = self.app.standard.sql.build(
                    Sql("{}" + comment + "{}", 1, 2)
                )
                self.assertEqual((statement.text, statement.values), ("? ?", (1, 2)))

    async def test_the_driver_reads_each_placeholder_as_one(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        text = "SELECT /* ? {} ' */{}, -- ? it's\n{}/*+ ? */"
        statement = self.app.standard.sql.build(Sql(text, "a", "b"))
        self.assertEqual(statement.text, "SELECT /* ? {} ' */?, -- ? it's\n?/*+ ? */")
        row = connection.execute(statement.text, statement.values).fetchone()
        self.assertEqual(row, ("a", "b"))

    async def test_a_fragment_ending_in_a_comment_swallows_nothing(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for sql in (
            Sql("SELECT {}, {}", Sql("1 -- c"), 2),
            Sql("SELECT {}, {}", Sql("{} -- c", 1), 2),
        ):
            with self.subTest(sql.text, values=sql.values):
                try:
                    statement = self.app.standard.sql.build(sql)
                except SqlStatementError:
                    continue
                row = connection.execute(statement.text, statement.values).fetchone()
                self.assertEqual(row, (1, 2))

    async def test_the_driver_hook_sees_the_comments_kept(self) -> None:
        statement = self.app.psycopg.sql.build(Sql("{} -- %s\n/* %% */", 1))
        self.assertEqual(statement.text, "%s -- %%s\n/* %%%% */")
        for text in ("SELECT 1 -- %s", "SELECT /* %s */ 1"):
            with self.subTest(text), self.assertRaises(SqlStatementError):
                self.app.connector.sql.build(Sql(text))


class DialectDroppedTestCase(ProjectTestCase):
    """What starts and ends a comment is of the dialect."""

    app = ProjectFixture(RichProject)

    async def test_the_comments_of_the_dialect_are_dropped(self) -> None:
        for text, expected in (
            ("a# c", "a "),
            ("a#{} '\nb", "a \nb"),
            ("a# c\rb", "a \rb"),
            ("a-- c\rb", "a \rb"),
            ("a--\nb", "a \nb"),
            ("a--", "a "),
            # no comment of this dialect without a space
            ("5--1", "5--1"),
            # nested: one comment, one space
            ("a/* /* {} */ ' */b", "a b"),
            ("a/* 1 /* 2 /* 3 */ */ */b", "a b"),
            # a literal by a backslash or by its tag
            (r"E'\' /* a */ #' /* c */", r"E'\' /* a */ #'  "),
            ("$a$ /*! x */ -- y $a$ # c", "$a$ /*! x */ -- y $a$  "),
        ):
            with self.subTest(text):
                statement = self.app.queries.sql.build(Sql(text))
                self.assertEqual((statement.text, statement.values), (expected, ()))

    async def test_the_values_around_them_are_bound(self) -> None:
        statement = self.app.queries.sql.build(
            Sql("{}/* /* {} */ {} */{}# {}\r{}", 1, 2, 3)
        )
        self.assertEqual(statement.text, "? ? \r?")
        self.assertEqual(statement.values, (1, 2, 3))

    async def test_a_hint_of_a_nested_dialect_is_refused(self) -> None:
        with self.assertRaises(SqlStatementError):
            self.app.queries.sql.build(Sql("/*+ /* a */ */"))


class DialectKeptTestCase(ProjectTestCase):
    app = ProjectFixture(RichProject, configs=KEEP)

    async def test_the_comments_of_the_dialect_pass_as_written(self) -> None:
        for comment in ("/* /* {} */ {} */", "# {}\r", "-- {}\r"):
            with self.subTest(comment):
                statement = self.app.queries.sql.build(Sql("{}" + comment + "{}", 1, 2))
                self.assertEqual(statement.text, f"?{comment}?")


class KeepingSqlTemplateBuilder(StandardSqlTemplateBuilder):
    @t.override
    def _is_keeping_comments(self) -> bool:
        return True


class DroppingSqlTemplateBuilder(StandardSqlTemplateBuilder):
    @t.override
    def _is_keeping_comments(self) -> bool:
        return False


class KeepingQueriesUnit(StandardSqlQueriesUnit):
    sql = Slot(KeepingSqlTemplateBuilder)


class DroppingQueriesUnit(StandardSqlQueriesUnit):
    sql = Slot(DroppingSqlTemplateBuilder)


class HooksProject(DialectsProject):
    keeping = Slot(KeepingQueriesUnit)
    dropping = Slot(DroppingQueriesUnit)


class HookTestCase(ProjectTestCase):
    app = ProjectFixture(HooksProject)
    keeping_app = ProjectFixture(HooksProject, configs=KEEP)

    async def test_a_builder_overriding_the_hook_keeps_them_for_itself(
        self,
    ) -> None:
        sql = Sql("SELECT /*+ x */ 1 /* shop */")
        self.assertEqual(self.app.keeping.sql.build(sql).text, sql.text)
        with self.assertRaises(SqlStatementError):
            self.app.standard.sql.build(sql)
        statement = self.app.standard.sql.build(Sql("SELECT 1 /* shop */"))
        self.assertEqual(statement.text, "SELECT 1  ")

    async def test_the_hook_wins_over_the_config(self) -> None:
        sql = Sql("SELECT 1 /* shop */")
        self.assertEqual(self.keeping_app.standard.sql.build(sql).text, sql.text)
        self.assertEqual(self.keeping_app.dropping.sql.build(sql).text, "SELECT 1  ")

    async def test_the_code_comment_is_left_out_where_the_hook_keeps(self) -> None:
        statement = self.app.keeping.sql.build(Sql("SELECT /*! x */ 1"))
        self.assertEqual(statement.text, "SELECT   1")


class ShopSqlTemplateBuilder(SqliteSqlTemplateBuilder):
    @t.override
    def _is_keeping_comments(self) -> bool:
        return True


class ShopSqlQueriesUnit(SqliteSqlQueriesUnit):
    sql = Slot(ShopSqlTemplateBuilder)


class ShopDatabase(DefaultSqliteDatabase):
    queries = Slot(ShopSqlQueriesUnit)


class ShopSqlDatabasesUnit(SqliteSqlDatabasesUnit):
    shop = Slot(ShopDatabase)


class ShopSqlUnit(SqliteSqlUnit):
    databases = Slot(ShopSqlDatabasesUnit)


class ShopProject(SqliteProject):
    sql = Slot(ShopSqlUnit)


class DatabaseTestCase(ProjectTestCase):
    app = ProjectFixture(ShopProject)
    keeping_app = ProjectFixture(SqliteProject, configs=KEEP)

    async def test_one_database_keeps_them_and_the_other_drops_them(self) -> None:
        sql = Sql("SELECT {} /* tag */", 1)
        shop = await self.app.sql.databases.shop
        default = await self.app.sql.databases.default
        kept = shop.queries.sql.build(sql)
        dropped = default.queries.sql.build(sql)
        self.assertEqual(kept.text, "SELECT ? /* tag */")
        self.assertEqual(dropped.text, "SELECT ?  ")
        for db, statement in ((shop, kept), (default, dropped)):
            async with db.transaction() as tx:
                self.assertEqual(await tx.fetch_one(statement), (1,))

    async def test_the_config_keeps_them_for_a_database_of_sqlite(self) -> None:
        db = await self.keeping_app.sql.databases.default
        statement = db.queries.sql.build(Sql("SELECT {} /*+ x */ -- tag", 1))
        self.assertEqual(statement.text, "SELECT ? /*+ x */ -- tag")
        async with db.transaction() as tx:
            self.assertEqual(await tx.fetch_one(statement), (1,))
