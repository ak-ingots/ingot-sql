import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

from py_bootstrap.discovery import load
from py_bootstrap.errors import (
    BootstrapError,
    InvalidParamError,
    UnknownParamError,
)
from py_bootstrap.plan import make_plan
from py_bootstrap.testing import BootstrapContractMixin, built

black = __import__("black") if find_spec("black") else None

PJ_REF = "ingot-sql/project"

PJ_PACKAGE = {"name": "demo-shop", "parent": "shop"}
PJ_FLAT: dict[str, str] = {}
PJ_ONE = {"name": "shop"}
PJ_LONG = {"name": "payment-gateway-adapter", "parent": "ingot_shop.contrib"}


class DomainTestCase(BootstrapContractMixin, unittest.TestCase):
    DOMAIN = "ingot-sql"
    PARAMS = {PJ_REF: PJ_PACKAGE}


class ProjectFilesTestCase(unittest.TestCase):
    def test_a_package_has_the_files_of_the_project_in_its_parent(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in ("project.py", "settings.py", "logging.py", "sql.py"):
                self.assertTrue((package / name).is_file(), name)
            self.assertTrue((out / "tests/demo_shop/test_project.py").is_file())

    def test_a_flat_application_has_its_units_in_extensions(self) -> None:
        with built(PJ_REF, PJ_FLAT) as out:
            self.assertTrue((out / "project.py").is_file())
            for name in ("settings.py", "logging.py", "sql.py"):
                self.assertTrue((out / "extensions" / name).is_file(), name)
            self.assertFalse((out / "__init__.py").exists())

    def test_the_files_of_ingots_project_are_there_too(self) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            self.assertTrue((out / "shop/demo_shop/__main__.py").is_file())
            self.assertTrue((out / "shop/demo_shop/__init__.py").is_file())

    def test_the_sql_files_are_the_ones_of_this_bootstrap_not_the_include(
        self,
    ) -> None:
        with built(PJ_REF, PJ_PACKAGE) as out:
            package = out / "shop/demo_shop"
            for name in ("project.py", "settings.py", "logging.py", "sql.py"):
                self.assertIn("ingot_sql", (package / name).read_text(), name)
            self.assertNotIn("ingot_sql", (package / "__main__.py").read_text())


class ProjectContentTestCase(unittest.TestCase):
    def source(self, params: dict[str, str], path: str) -> str:
        with built(PJ_REF, params) as out:
            return (out / path).read_text()

    def test_the_project_is_the_sqlite_project_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "shop/demo_shop/project.py", "class DemoShopProject("),
            (PJ_FLAT, "project.py", "class AppProject("),
            (
                PJ_LONG,
                "ingot_shop/contrib/payment_gateway_adapter/project.py",
                "class PaymentGatewayAdapterProject(",
            ),
        )
        for params, path, header in cases:
            with self.subTest(params=params):
                text = self.source(params, path)
                self.assertIn(header, text)
                self.assertIn("(SqliteProject):", text)
                self.assertIn(
                    "from ingot_sql.contrib.aiosqlite import SqliteProject", text
                )

    def test_the_project_has_the_slots_of_its_three_units(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("settings = Slot(DemoShopSettingsUnit)", text)
        self.assertIn("logging = Slot(DemoShopLoggingUnit)", text)
        self.assertIn("sql = Slot(DemoShopSqlUnit)", text)

    def test_a_package_imports_its_units_relatively(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertIn("from .logging import DemoShopLoggingUnit", text)
        self.assertIn("from .settings import DemoShopSettingsUnit", text)
        self.assertIn("from .sql import DemoShopSqlUnit", text)

    def test_a_flat_application_imports_its_units_from_extensions(self) -> None:
        text = self.source(PJ_FLAT, "project.py")
        self.assertIn("from extensions.settings import AppSettingsUnit", text)
        self.assertIn("from extensions.sql import AppSqlUnit", text)

    def test_the_env_prefix_is_set_in_a_flat_application_only(self) -> None:
        flat = self.source(PJ_FLAT, "project.py")
        self.assertIn('env_configs_prefix = "APP"', flat)
        package = self.source(PJ_PACKAGE, "shop/demo_shop/project.py")
        self.assertNotIn("env_configs_prefix =", package)
        self.assertIn("env_configs_prefix is inherited", package)

    def test_the_configs_extend_the_sqlite_configs(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopConfigs(SqliteConfigs):", text)
        self.assertIn(
            "from ingot_sql.contrib.aiosqlite import SqliteConfigs, SqliteSettingsUnit",
            text,
        )
        self.assertIn("DEMO_SHOP_LOGGING_LEVEL = LogLevelConfig(logging.INFO)", text)

    def test_the_settings_unit_extends_the_sqlite_settings_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/settings.py")
        self.assertIn("class DemoShopSettingsUnit(SqliteSettingsUnit):", text)
        self.assertIn("configs = Slot(DemoShopConfigs)", text)

    def test_the_logging_unit_extends_the_sql_logging_unit(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/logging.py")
        self.assertIn("class DemoShopLoggingUnit(SqlLoggingUnit):", text)
        self.assertIn("from ingot_sql.logging import SqlLoggingUnit", text)
        self.assertIn("@t.override", text)
        self.assertIn('project: "DemoShopProject"', text)
        self.assertIn("from .project import DemoShopProject", text)

    def test_the_sql_unit_holds_the_schema_of_the_application(self) -> None:
        text = self.source(PJ_PACKAGE, "shop/demo_shop/sql.py")
        self.assertIn("class DemoShopSqlUnit(SqliteSqlUnit):", text)
        self.assertIn("class DemoShopSqlSchemaUnit(SqlSchemaUnit):", text)
        self.assertIn("schema = Slot(DemoShopSqlSchemaUnit)", text)
        self.assertIn("from ingot_sql.contrib.aiosqlite import SqliteSqlUnit", text)
        self.assertIn("from ingot_sql.sql.schema import SqlSchemaUnit", text)

    def test_the_flat_application_names_its_classes_after_app(self) -> None:
        text = self.source(PJ_FLAT, "extensions/sql.py")
        self.assertIn("class AppSqlUnit(SqliteSqlUnit):", text)
        self.assertIn("class AppSqlSchemaUnit(SqlSchemaUnit):", text)

    def test_the_test_is_the_one_of_the_project(self) -> None:
        text = self.source(PJ_PACKAGE, "tests/demo_shop/test_project.py")
        self.assertIn("from shop.demo_shop import DemoShopProject", text)

    def test_the_classes_of_a_long_name_are_all_made(self) -> None:
        text = self.source(PJ_LONG, "ingot_shop/contrib/payment_gateway_adapter/sql.py")
        self.assertIn("class PaymentGatewayAdapterSqlUnit(SqliteSqlUnit):", text)


class ProjectNextStepsTestCase(unittest.TestCase):
    def steps(self, params: dict[str, str]) -> str:
        with tempfile.TemporaryDirectory() as name:
            plan = make_plan(load(PJ_REF), Path(name), params)
        self.assertTrue(plan.next_steps)
        return "\n".join(plan.next_steps)

    def test_the_next_steps_are_told_filled_in(self) -> None:
        for params in (PJ_PACKAGE, PJ_FLAT, PJ_ONE, PJ_LONG):
            with self.subTest(params=params):
                self.assertNotRegex(self.steps(params), r"@[A-Z_]+@")

    def test_the_next_steps_name_the_extra_and_the_configs(self) -> None:
        text = self.steps(PJ_PACKAGE)
        self.assertIn("aiosqlite", text)
        self.assertIn("SQLITE_DEFAULT_PATH", text)
        self.assertIn("sql.databases.default", text)
        self.assertIn("SQL_LOGGING_LEVEL", text)
        self.assertIn("settings list", text)

    def test_the_next_steps_name_the_schema_unit_of_the_name(self) -> None:
        self.assertIn("DemoShopSqlSchemaUnit", self.steps(PJ_PACKAGE))
        self.assertIn("AppSqlSchemaUnit", self.steps(PJ_FLAT))

    def test_the_steps_of_this_bootstrap_come_before_the_ones_of_the_include(
        self,
    ) -> None:
        text = self.steps(PJ_PACKAGE)
        ours = text.index("SQLITE_DEFAULT_PATH")
        theirs = text.index("python -m shop.demo_shop")
        self.assertLess(ours, theirs)

    def test_the_command_to_run_is_the_one_of_the_name(self) -> None:
        cases = (
            (PJ_PACKAGE, "python -m shop.demo_shop"),
            (PJ_FLAT, "python ."),
            (PJ_ONE, "python -m shop"),
        )
        for params, command in cases:
            with self.subTest(params=params):
                self.assertIn(command, self.steps(params))


class ProjectParamsTestCase(unittest.TestCase):
    def test_only_the_name_and_the_parent_are_params(self) -> None:
        for key in ("rpc", "contract", "unit", "project"):
            with self.subTest(key=key):
                with self.assertRaises(UnknownParamError):
                    with built(PJ_REF, {**PJ_PACKAGE, key: "x"}):
                        pass

    def test_no_param_is_required(self) -> None:
        with built(PJ_REF, PJ_FLAT):
            pass

    def test_a_name_that_is_not_kebab_or_snake_case_is_refused(self) -> None:
        for name in ("Demo", "demo shop", "1demo", "demo--shop", "-demo"):
            with self.subTest(name=name):
                with self.assertRaises(InvalidParamError):
                    with built(PJ_REF, {"name": name}):
                        pass

    def test_a_name_that_cannot_be_a_package_is_refused(self) -> None:
        for name in ("for", "ingots"):
            with self.subTest(name=name):
                with self.assertRaises(BootstrapError):
                    with built(PJ_REF, {"name": name}):
                        pass

    def test_a_parent_needs_a_name(self) -> None:
        with self.assertRaisesRegex(BootstrapError, "needs a `name`"):
            with built(PJ_REF, {"parent": "shop"}):
                pass


class ProjectFormatTestCase(unittest.TestCase):
    def test_the_generated_files_are_valid(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE, PJ_LONG):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    compile(path.read_text(), str(path), "exec")

    def test_the_generated_files_of_usual_names_are_formatted(self) -> None:
        for params in (PJ_FLAT, PJ_ONE, PJ_PACKAGE):
            with self.subTest(params=params), built(PJ_REF, params) as out:
                for path in sorted(out.rglob("*.py")):
                    text = path.read_text()
                    for number, line in enumerate(text.splitlines(), 1):
                        self.assertLessEqual(len(line), 88, f"{path.name}:{number}")
                    if black is not None:
                        formatted = black.format_str(text, mode=black.Mode())
                        self.assertEqual(text, formatted, path.name)
