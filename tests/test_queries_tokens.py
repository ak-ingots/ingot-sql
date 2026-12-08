"""
What a template of the standard dialect holds: literals, quoted names and
comments passing as written, braces and placeholders outside them, and
everything refused. The promise is of the statement coming out: no value in
its text, every placeholder read by the driver as one, and no other.
"""

import sqlite3
from collections.abc import Iterator

from ingots.testing import ProjectFixture, ProjectTestCase

from ingot_sql.sql import Sql, SqlName, SqlStatementError

from .dialects import DialectsProject

# the opening and the closing of what passes as written
CONSTRUCTS = (
    ("'", "'"),
    ('"', '"'),
    ("`", "`"),
    ("[", "]"),
    ("/*", "*/"),
    ("-- ", "\n"),
)

BRACES = ("{}", "{name}", "{0}", "{", "}", "{{", "}}")

HOSTILE = (
    "' OR 1=1 -- ",
    "\\'; DROP TABLE t; --",
    "\n",
    "*/",
    "%s",
    "{}",
    '"',
    "?",
    "?1",
    ":name",
)

# what sqlite3 reads as a placeholder
MARKERS = ("?", "?1", "?999", ":name", ":1", "@name", "$name", "$1", "#name")

# a template and its text, a ``?`` for each value it takes
ACCEPTED = (
    # none of these opens anything inside another
    ('"it\'s" {}', '"it\'s" ?'),
    ("`it's` {}", "`it's` ?"),
    ("[it's] {}", "[it's] ?"),
    ("-- it's\n{}", "-- it's\n?"),
    ('/* " */ {}', '/* " */ ?'),
    ("/* ' ` [ */ {}", "/* ' ` [ */ ?"),
    ('-- " ` [ /*\n{}', '-- " ` [ /*\n?'),
    ("/* -- */ {}", "/* -- */ ?"),
    ("'--' {}", "'--' ?"),
    ("'/*' {}", "'/*' ?"),
    ("'*/' {}", "'*/' ?"),
    ("'#' {}", "'#' ?"),
    ("'\"' {}", "'\"' ?"),
    ("'`[' {}", "'`[' ?"),
    ('"--" {}', '"--" ?'),
    ('"/*" {}', '"/*" ?'),
    # right against a placeholder
    ("'a'{}", "'a'?"),
    ("{}'a'", "?'a'"),
    ('"a"{}', '"a"?'),
    ('{}"a"', '?"a"'),
    ("`a`{}", "`a`?"),
    ("[a]{}", "[a]?"),
    ("{}--x", "?--x"),
    ("{}/* x */", "?/* x */"),
    ("/**/{}", "/**/?"),
    ("-{}", "-?"),
    # a quote escaped by doubling, a backslash a character
    ("'' {}", "'' ?"),
    ("'''' {}", "'''' ?"),
    ("'a''' {}", "'a''' ?"),
    ("'it''s {}' {}", "'it''s {}' ?"),
    ("'a\\' {}", "'a\\' ?"),
    ("'a\\\\' {}", "'a\\\\' ?"),
    ('"a""{}" {}', '"a""{}" ?'),
    ('"a\\" {}', '"a\\" ?'),
    ("`a``{}` {}", "`a``{}` ?"),
    # what other dialects read otherwise
    ("E'a\\' {}", "E'a\\' ?"),
    ("# {}", "# ?"),
    ("/* /* */ {}", "/* /* */ ?"),
    ("/*! x */ {}", "/*! x */ ?"),
    # a comment: of a line to its end, of a block across lines
    ("-- {}", None),
    ("5--{}", None),
    ("/* {}\n{} */", None),
    ("-- a\n{} -- {}", "-- a\n? -- {}"),
    ("/**/", None),
    # a literal across lines
    ("'a\n{}' {}", "'a\n{}' ?"),
    # braces of the text outside everything
    ("{{}}", "{}"),
    ("{{{}}}", "{?}"),
    ("{{{{}}}}", "{{}}"),
    ("{{name}}", "{name}"),
    ("}} {{", "} {"),
    ("{}{{}}", "?{}"),
    # a literal passes as it is, a placeholder next to it bound
    ("'{}' AND a = {}", "'{}' AND a = ?"),
    ("'{{}}' {}", "'{{}}' ?"),
    ("'{{1,2},{3,4}}' {}", "'{{1,2},{3,4}}' ?"),
    ("'{\"a\": 1}' {}", "'{\"a\": 1}' ?"),
)


def accepted() -> Iterator[tuple[str, str, int]]:
    """The accepted templates: text, expected text, placeholders."""
    for text, expected in ACCEPTED:
        expected = text if expected is None else expected
        yield text, expected, expected.count("?")


class TemplateTestCase(ProjectTestCase):
    app = ProjectFixture(DialectsProject)

    async def test_braces_inside_a_literal_a_name_or_a_comment_pass(self) -> None:
        for opening, closing in CONSTRUCTS:
            for braces in BRACES:
                text = f"SELECT {opening}{braces}{closing}"
                with self.subTest(text):
                    statement = self.app.standard.sql.build(Sql(text))
                    self.assertEqual((statement.text, statement.values), (text, ()))

    async def test_braces_inside_take_no_value(self) -> None:
        for opening, closing in CONSTRUCTS:
            for braces in BRACES:
                text = f"SELECT {opening}{braces}{closing}"
                with self.subTest(text), self.assertRaises(SqlStatementError):
                    self.app.standard.sql.build(Sql(text, " OR 1=1 -- "))

    async def test_a_placeholder_after_each_of_them_is_bound(self) -> None:
        for opening, closing in CONSTRUCTS:
            text = f"SELECT {opening}{{}}{closing} , "
            with self.subTest(text):
                statement = self.app.standard.sql.build(Sql(text + "{}", 7))
                self.assertEqual((statement.text, statement.values), (text + "?", (7,)))

    async def test_a_template_is_rendered_as_the_dialect_reads_it(self) -> None:
        for text, expected, count in accepted():
            with self.subTest(text):
                values = tuple(range(count))
                statement = self.app.standard.sql.build(Sql(text, *values))
                self.assertEqual((statement.text, statement.values), (expected, values))

    async def test_hostile_values_change_nothing_but_the_values(self) -> None:
        for text, expected, count in accepted():
            for hostile in HOSTILE:
                with self.subTest(text, hostile=hostile):
                    values = (hostile,) * count
                    statement = self.app.standard.sql.build(Sql(text, *values))
                    self.assertEqual(
                        (statement.text, statement.values), (expected, values)
                    )

    async def test_the_driver_reads_each_placeholder_as_one(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for text, count, literals in (
            ("SELECT '{}', {}", 1, ("{}",)),
            ("SELECT '{{1,2},{3,4}}', {}", 1, ("{{1,2},{3,4}}",)),
            ("SELECT '{\"a\": 1}', {}", 1, ('{"a": 1}',)),
            ("SELECT 'a\\', {}", 1, ("a\\",)),
            ("SELECT 'a''', {}", 1, ("a'",)),
            ("SELECT '? -- /*', {}", 1, ("? -- /*",)),
            ('SELECT 1 AS "{} ""\'?", {}', 1, (1,)),
            ("SELECT 1 AS `{} ``'?`, {}", 1, (1,)),
            ("SELECT 1 AS [it's {} ?], {}", 1, (1,)),
            ("SELECT /* {} ' \" ? */ {}", 1, ()),
            ("SELECT -- it's {} ?\n{}", 1, ()),
            ("SELECT 'x', {}/* a */, /**/{}--x", 2, ("x",)),
        ):
            for hostile in HOSTILE:
                with self.subTest(text, hostile=hostile):
                    values = (hostile,) * count
                    statement = self.app.standard.sql.build(Sql(text, *values))
                    # sqlite3 refuses a number of values not that of the
                    # placeholders it reads
                    row = connection.execute(
                        statement.text, statement.values
                    ).fetchone()
                    self.assertEqual(row, literals + values)

    async def test_a_brace_alone_or_with_anything_in_it_is_refused(self) -> None:
        for text in (
            "{name}",
            "{0}",
            "{!r}",
            "{:}",
            "{:d}",
            "{ }",
            "{",
            "}",
            "{{}",
            "{}}",
            "}{",
            "{{}}}",
            "{'a'}",
            "{/**/}",
        ):
            for values in ((), (1,)):
                with (
                    self.subTest(text, values=values),
                    self.assertRaises(SqlStatementError),
                ):
                    self.app.standard.sql.build(Sql(f"SELECT {text}", *values))

    async def test_a_quote_or_a_comment_not_closed_is_refused(self) -> None:
        for text in (
            "'",
            '"',
            "`",
            "[",
            "/*",
            "/*/",
            "'a",
            '"a',
            "`a",
            "[a",
            "/* a",
            "/* a *",
            "a'''",
            "'a''",
            "'''",
            '"a""',
            "`a``",
            "'a' 'b",
            "E'a\\''",
            # closed by another kind
            "'a\"",
            "\"a'",
            "`a'",
            "'a`",
            "[a'",
            "'a]",
            "'a*/",
            "/* a '",
            "/* a --",
            "-- a\n'",
        ):
            with self.subTest(text), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(Sql(f"SELECT {text}"))

    async def test_a_placeholder_in_what_is_not_closed_is_refused(self) -> None:
        for text in (
            "'{}",
            '"{}',
            "`{}",
            "[{}",
            "/* {}",
            "'a'' {}",
            "E'a\\'' {}",
            "{} '",
            "{} /*",
        ):
            with self.subTest(text), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(Sql(f"SELECT {text}", 1))

    async def test_the_values_must_match_the_placeholders(self) -> None:
        for sql in (
            Sql("SELECT {}"),
            Sql("SELECT 1", 1),
            Sql("SELECT {}, {}", 1),
            Sql("SELECT {}", 1, 2),
            Sql("SELECT {{}}", 1),
            Sql("SELECT {}", Sql("{}")),
            Sql("SELECT {}", Sql("1", 2)),
            # as many in all, not in each template
            Sql("SELECT {}", Sql("{}", 1, 2)),
            Sql("SELECT {}, {}", Sql("1", 2)),
        ):
            with (
                self.subTest(sql.text, values=sql.values),
                self.assertRaises(SqlStatementError),
            ):
                self.app.standard.sql.build(sql)


class DriverPlaceholderTestCase(ProjectTestCase):
    """The driver reads the placeholders of the builder, and no other."""

    app = ProjectFixture(DialectsProject)

    async def test_a_placeholder_of_the_author_is_refused(self) -> None:
        for marker in MARKERS:
            for sql in (
                Sql(f"SELECT {marker}"),
                Sql(f"SELECT {marker}, {{}}", 1),
                Sql(f"SELECT {{}}, {marker}", 1),
                Sql(f"SELECT ({marker})"),
                Sql(f"SELECT 1={marker}"),
                Sql(f"SELECT 'a'||{marker}"),
                Sql(f"SELECT /**/{marker}"),
                Sql(f"SELECT -- c\n{marker}"),
                Sql("SELECT {}", Sql(marker)),
                Sql("SELECT {}", Sql("{}", Sql(f"1 = {marker}"))),
                Sql("SELECT {}, {}", 1, Sql(marker)),
            ):
                with (
                    self.subTest(marker, text=sql.text, values=sql.values),
                    self.assertRaises(SqlStatementError),
                ):
                    self.app.standard.sql.build(sql)

    async def test_a_dollar_quote_is_no_literal_but_a_placeholder(self) -> None:
        for sql in (Sql("SELECT $a$ {} $a$"), Sql("SELECT $a$ {} $a$", 1)):
            with (
                self.subTest(values=sql.values),
                self.assertRaises(SqlStatementError),
            ):
                self.app.standard.sql.build(sql)

    async def test_the_same_in_a_literal_a_name_or_a_comment_passes(self) -> None:
        for opening, closing in CONSTRUCTS:
            for marker in MARKERS:
                text = f"SELECT {opening}{marker}{closing} , "
                for sql in (
                    Sql(text + "{}", 7),
                    Sql("{}{}", Sql(text), 7),
                ):
                    with self.subTest(text, template=sql.text):
                        statement = self.app.standard.sql.build(sql)
                        self.assertEqual(
                            (statement.text, statement.values), (text + "?", (7,))
                        )

    async def test_a_digit_against_a_placeholder_is_refused(self) -> None:
        for sql in (
            Sql("SELECT {}1", 5),
            Sql("SELECT {}0", 5),
            Sql("SELECT ({}23)", 5),
            Sql("SELECT {}, {}1", 5, 6),
            # glued out of two texts
            Sql("SELECT {}{}", 5, Sql("1")),
            Sql("SELECT {}1", Sql("{}", 5)),
            Sql("SELECT {}", Sql("{}1", 5)),
            Sql("SELECT {}{}", Sql("{}", 5), Sql("1")),
            Sql("SELECT {}{}{}", 5, Sql(""), Sql("1")),
        ):
            with (
                self.subTest(sql.text, values=sql.values),
                self.assertRaises(SqlStatementError),
            ):
                self.app.standard.sql.build(sql)

    async def test_a_digit_apart_from_a_placeholder_is_left_to_it(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for sql, text, row in (
            (Sql("SELECT {}, 1", 5), "SELECT ?, 1", (5, 1)),
            (Sql("SELECT {},1", 5), "SELECT ?,1", (5, 1)),
            (Sql("SELECT {}+1", 5), "SELECT ?+1", (6,)),
            (Sql("SELECT 1+{}", 5), "SELECT 1+?", (6,)),
            (Sql("SELECT ({})", 5), "SELECT (?)", (5,)),
            (Sql("SELECT {}\n+1", 5), "SELECT ?\n+1", (6,)),
            (Sql("SELECT {}{}", 5, Sql(" + 1")), "SELECT ? + 1", (6,)),
            (Sql("SELECT {}, {}", Sql("{}", 5), Sql("1")), "SELECT ?, 1", (5, 1)),
            (Sql("SELECT {}||'1'", "a"), "SELECT ?||'1'", ("a1",)),
        ):
            with self.subTest(sql.text, values=sql.values):
                statement = self.app.standard.sql.build(sql)
                self.assertEqual(statement.text, text)
                self.assertEqual(
                    connection.execute(statement.text, statement.values).fetchone(),
                    row,
                )

    async def test_a_placeholder_glued_out_of_two_texts_is_refused(self) -> None:
        for sql in (
            Sql("SELECT {}{}", Sql(":"), Sql("name")),
            Sql("SELECT :{}", Sql("name")),
            Sql("SELECT {}name", Sql("@")),
            Sql("SELECT ${}", Sql("name")),
            Sql("SELECT {}{}", Sql("$"), Sql("1")),
            Sql("SELECT #{}", Sql("name")),
            Sql("SELECT {}", Sql("{}name", Sql(":"))),
        ):
            with (
                self.subTest(sql.text, values=sql.values),
                self.assertRaises(SqlStatementError),
            ):
                self.app.standard.sql.build(sql)


class FragmentTestCase(ProjectTestCase):
    """
    A fragment never changes what the text around it means: it is refused,
    or rendered with nothing swallowed and no placeholder inside a literal
    or a comment. Either will do.
    """

    app = ProjectFixture(DialectsProject)

    async def test_a_fragment_ending_in_a_comment_swallows_nothing(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        commented = Sql("1 -- c")
        for sql, expected in (
            (Sql("SELECT {}, {}", commented, 2), (1, 2)),
            (Sql("SELECT {}, {}", Sql("{}", commented), 2), (1, 2)),
            (Sql("SELECT {}, {}", Sql("{} -- c", 1), 2), (1, 2)),
            (Sql("SELECT 1 WHERE {} AND 2 = {}", Sql("1 = 1 -- c"), 3), None),
            (Sql("SELECT 1 {} WHERE 1 = {}", Sql("-- c"), 2), None),
        ):
            with self.subTest(sql.text, values=sql.values):
                try:
                    statement = self.app.standard.sql.build(sql)
                except SqlStatementError:
                    continue
                row = connection.execute(statement.text, statement.values).fetchone()
                self.assertEqual(row, expected)

    async def test_two_quotes_of_two_texts_do_not_become_one(self) -> None:
        for sql in (
            Sql("SELECT {}{}", SqlName("a"), SqlName("b")),
            Sql("SELECT {}{}", Sql("'a'"), Sql("'b'")),
        ):
            with self.subTest(sql.values), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(sql)

    async def test_a_comment_is_not_made_of_two_texts(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for sql in (
            Sql("SELECT 5 -{}, {}", Sql("-1"), 2),
            Sql("SELECT 5 {}-1, {}", Sql("-"), 2),
        ):
            with self.subTest(sql.text):
                try:
                    statement = self.app.standard.sql.build(sql)
                except SqlStatementError:
                    continue
                row = connection.execute(statement.text, statement.values).fetchone()
                self.assertEqual(row, (6, 2))

    async def test_fragments_put_no_placeholder_into_quotes_or_comments(
        self,
    ) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for opening, closing in CONSTRUCTS[:-1]:
            sql = Sql("SELECT 1, {} {} {}", Sql(opening), " OR 1=1 -- ", Sql(closing))
            with self.subTest(opening):
                try:
                    statement = self.app.standard.sql.build(sql)
                except SqlStatementError:
                    continue
                # fails unless the driver reads the one placeholder
                connection.execute(statement.text, statement.values)

    async def test_a_quote_closed_by_a_fragment_lets_nothing_out(self) -> None:
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        for sql in (
            Sql("SELECT '{}", Sql("'")),
            Sql("SELECT {}{}'", Sql("'"), Sql("a")),
        ):
            with self.subTest(sql.text):
                try:
                    statement = self.app.standard.sql.build(sql)
                except SqlStatementError:
                    continue
                self.assertEqual(statement.values, ())
                connection.execute(statement.text)

    async def test_a_quote_closed_by_a_fragment_takes_no_value(self) -> None:
        for sql in (
            Sql("SELECT '{}", Sql("'"), "x"),
            Sql("SELECT '{}'", "x"),
            Sql("SELECT {}", Sql("'{}'", "x")),
        ):
            with self.subTest(sql.text), self.assertRaises(SqlStatementError):
                self.app.standard.sql.build(sql)
