"""The base of the contracts: a project to run on."""

__all__ = ("BaseSqlContract",)

import abc
import typing as t
import unittest

if t.TYPE_CHECKING:
    from ingot_sql.project import SqlProject

    TestCase: t.TypeAlias = unittest.IsolatedAsyncioTestCase
else:
    TestCase = abc.ABC


class BaseSqlContract(TestCase):
    """A contract: a subclass tells what it checks, a test case on what."""

    @abc.abstractmethod
    async def create_project(self) -> "SqlProject":
        """
        The project to run on, configured. The test case shuts it down, a
        ``ProjectFixture`` of ``ingots.testing`` for one.
        """
        raise NotImplementedError(f"{type(self).__qualname__}.create_project")

    @t.override
    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.project = await self.create_project()
