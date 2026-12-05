"""Runs the addon on its own: ``python -m ingot_sql logging info``."""

import sys

from ingots.defaults.cli import CommandRunner
from ingots.defaults.logging import configure_startup_logging

from .project import SqlProject


def main() -> None:
    configure_startup_logging()
    sys.exit(CommandRunner(SqlProject).run())


if __name__ == "__main__":
    main()
