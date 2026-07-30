import unittest

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from cogs.twitch_cog import TwitchCog
from db import DB, TwitchCategoryFilter, normalize_category_name
from db.config import Base


class CategoryMatchingTests(unittest.TestCase):
    def test_empty_filter_allows_every_category(self):
        self.assertTrue(TwitchCog.category_is_allowed("Just Chatting", set()))

    def test_matching_is_case_insensitive_and_normalizes_spaces(self):
        allowed = {normalize_category_name("Star Wars Battlefront II")}

        self.assertTrue(
            TwitchCog.category_is_allowed(
                "  STAR WARS   Battlefront ii  ", allowed
            )
        )

    def test_nonmatching_category_is_blocked(self):
        allowed = {normalize_category_name("Star Wars Battlefront II")}

        self.assertFalse(TwitchCog.category_is_allowed("Just Chatting", allowed))
        self.assertFalse(TwitchCog.category_is_allowed("", allowed))


class CategoryFilterDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_category_filters_are_isolated_by_guild(self):
        category_key = normalize_category_name("Just Chatting")
        async with self.sessions() as session:
            async with session.begin():
                session.add(
                    TwitchCategoryFilter(
                        guild_id=100,
                        category_key=category_key,
                        category_name="Just Chatting",
                    )
                )

        async with self.sessions() as session:
            db = DB(session)
            first_guild = await db.get_twitch_category_filters(100)
            second_guild = await db.get_twitch_category_filters(200)

        self.assertEqual(
            [item.category_name for item in first_guild], ["Just Chatting"]
        )
        self.assertEqual(second_guild, [])


if __name__ == "__main__":
    unittest.main()
