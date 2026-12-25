"""The bootstraps of the domain: what they build is formatted and runs."""

import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

REF = "ingot-sql/project"
FLAT: dict[str, str] = {}
PACKAGE = {"name": "demo-shop", "parent": "shop"}


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-sql"
    PARAMS = {REF: PACKAGE}


class ProjectTestCase(unittest.TestCase):
    def run_python(self, root: Path, *argv: str) -> str:
        done = subprocess.run(
            [sys.executable, "-m", *argv], cwd=root, capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout + done.stderr

    def test_the_project_built_runs_on_sqlite_with_its_own_units(self) -> None:
        for params, module, name, prefix in (
            (FLAT, "project", "App", "APP"),
            (PACKAGE, "shop.demo_shop.project", "DemoShop", "INGOT"),
        ):
            with self.subTest(module), built(REF, params) as out:
                for folder in (out / "tests", out / "tests/demo_shop"):
                    if folder.is_dir():  # a package is built into a repository
                        (folder / "__init__.py").touch()
                tests = self.run_python(out, "unittest", "discover", "-t", ".", "tests")
                self.assertRegex(tests, r"Ran [1-9]")
                (out / "show.py").write_text(
                    "from ingot_sql.contrib.aiosqlite import SqliteProject\n"
                    f"from {module} import {name}Project as Project\n"
                    "project = Project()\n"
                    "print(isinstance(project, SqliteProject))\n"
                    "print(project.env_configs_prefix)\n"
                    "print(type(project.sql.schema).__name__)\n"
                    "print('ingot_sql' in project.logging.build_loggers())\n"
                )
                self.assertEqual(
                    self.run_python(out, "show").split(),
                    ["True", prefix, f"{name}SqlSchemaUnit", "True"],
                )

    def test_the_files_built_are_formatted(self) -> None:
        for params in (FLAT, PACKAGE):
            with self.subTest(params=params), built(REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    for number, line in enumerate(text.splitlines(), 1):
                        self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                    if black is not None:
                        formatted = black.format_str(text, mode=black.Mode())
                        self.assertEqual(text, formatted, path.name)

    def test_the_next_steps_name_the_extra_the_configs_and_the_schema(self) -> None:
        for params, name in ((FLAT, "App"), (PACKAGE, "DemoShop")):
            with self.subTest(name):
                steps = make_plan(load(REF), Path("nowhere"), params).next_steps
                text = "\n".join(steps)
                self.assertNotRegex(text, r"@[A-Z_]+@")
                for told in ("aiosqlite", "SQLITE_DEFAULT_PATH", f"{name}SqlSchema"):
                    self.assertIn(told, text)
