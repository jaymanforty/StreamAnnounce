import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from checks import user_is_guild_staff
from db import DB, GuildStaffRole
from db.config import Base


def make_context(
    guild_id: int, role_ids: list[int], *, manage_guild: bool = False
):
    return SimpleNamespace(
        guild=SimpleNamespace(id=guild_id),
        author=SimpleNamespace(
            guild_permissions=SimpleNamespace(manage_guild=manage_guild),
            roles=[SimpleNamespace(id=role_id) for role_id in role_ids],
        ),
    )


class GuildStaffRoleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

        async with self.sessions() as session:
            async with session.begin():
                session.add_all(
                    [
                        GuildStaffRole(guild_id=100, role_id=10),
                        GuildStaffRole(guild_id=200, role_id=20),
                    ]
                )

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_staff_roles_are_isolated_by_guild(self):
        async with self.sessions() as session:
            db = DB(session)

            self.assertTrue(await db.has_staff_role(100, [10]))
            self.assertFalse(await db.has_staff_role(100, [20]))
            self.assertTrue(await db.has_staff_role(200, [20]))

    async def test_permission_check_uses_current_guild_roles(self):
        with patch("checks.async_session", self.sessions):
            allowed = await user_is_guild_staff(make_context(100, [10]))
            wrong_guild = await user_is_guild_staff(make_context(200, [10]))

        self.assertTrue(allowed)
        self.assertFalse(wrong_guild)

    async def test_manage_guild_is_always_a_secure_bootstrap(self):
        allowed = await user_is_guild_staff(
            make_context(300, [], manage_guild=True)
        )

        self.assertTrue(allowed)


if __name__ == "__main__":
    unittest.main()
