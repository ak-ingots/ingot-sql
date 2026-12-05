"""
The contracts of the addon (ADRs 0005, 0010 of the ecosystem): the guarantees of its
public API, as tests a consumer runs on its own classes. Nothing imports them at
runtime. A test case takes a contract and tells what to run it on::

    class AppDatabaseTestCase(SqlDatabaseContract, ProjectTestCase):
        server = ProjectFixture(AppProject)

        async def create_project(self) -> SqlProject:
            return self.server

        def hold_lock(self) -> AbstractAsyncContextManager[None]:
            ...
"""

__all__ = ("BaseSqlContract", "SqlDatabaseContract")

from .base import BaseSqlContract
from .database import SqlDatabaseContract
