"""
What a description of a syntax can tell beyond the dialect of the core: the
backslash, a quote closed by what opened it, nested comments, line ends.
"""

import typing as t

from ingots.defaults import Project
from ingots.puer import Slot
from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.settings import SqlSettingsUnit
from ingot_sql.sql import Sql, SqlStatementError
from ingot_sql.sql.queries import (
    SqlQueriesUnit,
    SqlQuote,
    SqlSyntax,
    SqlTemplateBuilder,
)


class Rich:
    pass


class RichSqlTemplateBuilder(SqlTemplateBuilder[Rich]):
    SYNTAX: t.ClassVar[SqlSyntax] = SqlSyntax(
        quotes=(
            SqlQuote(r"(?<![\w$])[Ee]'", "'", has_backslash=True),
            SqlQuote("'", "'"),
            SqlQuote(r"(?<![\w$])\$(?:[a-z]+)?\$", r"\g<0>", is_doubled=False),
        ),
        line_comment=r"--(?=\s|\Z)|#",
        placeholders=r"\$\d",
        line_end=r"[\r\n]",
        has_nested_comments=True,
    )


class RichSqlQueriesUnit(SqlQueriesUnit[Rich]):
    sql = Slot(RichSqlTemplateBuilder)


class RichProject(Project):
    settings = Slot(SqlSettingsUnit)
    queries = Slot(RichSqlQueriesUnit)


class SyntaxTestCase(ProjectTestCase):
    app = ProjectFixture(RichProject)

    async def test_what_the_syntax_tells_passes_as_written(self) -> None:
        for text in (
            r"E'a\'{}' ",
            r"E'a\\' ",
            "$$ {} ' $$ ",
            "$a$ {} $$ $b$ $a$ ",
        ):
            with self.subTest(text):
                statement = self.app.queries.sql.build(Sql("{} " + text + "{}", 1, 2))
                self.assertEqual(statement.text, f"? {text}?")

    async def test_a_comment_start_needing_a_space_binds_without_it(self) -> None:
        statement = self.app.queries.sql.build(Sql("5--{}", 1))
        self.assertEqual(statement.text, "5--?")

    async def test_what_is_refused_by_the_syntax(self) -> None:
        for sql in (
            Sql(r"E'a\' "),
            Sql("$a$ x $b$"),
            Sql("/* /* */"),
            Sql("SELECT $1"),
            # a comment made of two texts, its start needing a space
            Sql("5 --{}", Sql(" 1")),
        ):
            with self.subTest(sql.text), self.assertRaises(SqlStatementError):
                self.app.queries.sql.build(sql)

    async def test_the_end_of_a_name_opens_no_quote(self) -> None:
        with self.assertRaises(SqlStatementError):
            self.app.queries.sql.build(Sql("SELECT xe'\\' , $1 -- '"))
