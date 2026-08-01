import unittest

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from db import DB, GuildMemberSettings
from db.config import Base


class GuildMemberSettingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_auto_role_and_leave_settings_are_isolated_by_guild(self):
        async with self.sessions() as session:
            async with session.begin():
                session.add_all(
                    [
                        GuildMemberSettings(
                            guild_id=100,
                            auto_role_id=10,
                            leave_channel_id=1000,
                            leave_messages_enabled=True,
                        ),
                        GuildMemberSettings(
                            guild_id=200,
                            auto_role_id=20,
                            leave_messages_enabled=False,
                        ),
                    ]
                )

        async with self.sessions() as session:
            db = DB(session)
            first = await db.get_guild_member_settings(100)
            second = await db.get_guild_member_settings(200)
            missing = await db.get_guild_member_settings(300)

        self.assertEqual(first.auto_role_id, 10)
        self.assertEqual(first.leave_channel_id, 1000)
        self.assertTrue(first.leave_messages_enabled)
        self.assertEqual(second.auto_role_id, 20)
        self.assertFalse(second.leave_messages_enabled)
        self.assertIsNone(missing)


if __name__ == "__main__":
    unittest.main()
