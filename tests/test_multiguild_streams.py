import unittest
from types import SimpleNamespace

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from cogs.twitch_cog import STREAM_LIST_COLOR, TwitchCog
from db import DB, TwitchSettings, TwitchUser
from db.config import Base
from db.migrations import assign_legacy_stream_data, migrate_schema


def make_twitch_user(guild_id: int, username: str, display_name: str) -> TwitchUser:
    return TwitchUser(
        guild_id=guild_id,
        username=username,
        display_name=display_name,
        twitch_user_id=123,
        announce=True,
        profile_pic="https://example.com/profile.png",
    )


class GuildIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_same_streamer_can_belong_to_two_guilds_independently(self):
        async with self.sessions() as session:
            async with session.begin():
                session.add_all(
                    [
                        make_twitch_user(100, "same_user", "First Guild Name"),
                        make_twitch_user(200, "same_user", "Second Guild Name"),
                    ]
                )

        async with self.sessions() as session:
            db = DB(session)
            first = await db.get_twitch_user(100, "same_user")
            second = await db.get_twitch_user(200, "same_user")
            missing = await db.get_twitch_user(300, "same_user")

        self.assertEqual(first.display_name, "First Guild Name")
        self.assertEqual(second.display_name, "Second Guild Name")
        self.assertIsNone(missing)

    def test_live_notification_keys_include_the_guild(self):
        self.assertNotEqual(
            TwitchCog.notification_key(100, "same_user"),
            TwitchCog.notification_key(200, "same_user"),
        )


class StreamListEmbedTests(unittest.TestCase):
    def test_slash_command_newline_markers_become_real_line_breaks(self):
        message = TwitchCog.format_stream_list_message_input(
            "Heading\\n- First item\\n- Second item"
        )

        self.assertEqual(message, "Heading\n- First item\n- Second item")

    def test_embed_matches_directory_layout_and_links(self):
        users = [
            SimpleNamespace(
                stream_display_name="Airtorlope",
                username="airtorlope",
            ),
            SimpleNamespace(
                stream_display_name="Anyder",
                username="anyderr",
            ),
        ]

        embed = TwitchCog.build_stream_list_embed("BCL", users)

        self.assertEqual(embed.title, "List of BCL Streams!")
        self.assertIn("stream directory for **BCL**", embed.description)
        self.assertIn("**Airtorlope:**\nhttps://www.twitch.tv/airtorlope", embed.description)
        self.assertIn("**Anyder:**\nhttps://www.twitch.tv/anyderr", embed.description)

    def test_empty_guild_still_gets_a_useful_embed(self):
        embed = TwitchCog.build_stream_list_embed("New Guild", [])

        self.assertIn("No streams have been added yet.", embed.description)

    def test_custom_message_substitutes_server_and_customizes_color(self):
        embed = TwitchCog.build_stream_list_embed(
            "Nom_Carver",
            [],
            intro_message="Welcome to {server}'s creators!",
            color=0x7C3AED,
        )

        self.assertIn("Welcome to Nom\\_Carver's creators!", embed.description)
        self.assertNotIn("{server}", embed.description)
        self.assertEqual(embed.colour.value, 0x7C3AED)

    def test_default_stream_list_color_is_preserved(self):
        embed = TwitchCog.build_stream_list_embed("New Guild", [])

        self.assertEqual(embed.colour.value, STREAM_LIST_COLOR)

    def test_custom_message_preserves_newlines_and_markdown_lists(self):
        embed = TwitchCog.build_stream_list_embed(
            "TestBot",
            [],
            intro_message=(
                "Welcome to **{server}**!\n"
                "Here are our streamers:\n"
                "- Follow your favorites\n"
                "- Turn on notifications"
            ),
        )

        self.assertIn(
            "Here are our streamers:\n- Follow your favorites\n"
            "- Turn on notifications",
            embed.description,
        )


class StreamListColorTests(unittest.TestCase):
    def test_color_parser_accepts_supported_hex_formats(self):
        self.assertEqual(TwitchCog.parse_stream_list_color("#4AA3FF"), 0x4AA3FF)
        self.assertEqual(TwitchCog.parse_stream_list_color("0xabcdef"), 0xABCDEF)
        self.assertEqual(TwitchCog.parse_stream_list_color("ABCDEF"), 0xABCDEF)

    def test_color_parser_rejects_invalid_values(self):
        for color in ("#123", "#GGAAFF", "1234567", ""):
            with self.subTest(color=color):
                with self.assertRaises(ValueError):
                    TwitchCog.parse_stream_list_color(color)


class LegacyMigrationTests(unittest.TestCase):
    def test_original_schema_receives_multiguild_and_directory_columns(self):
        engine = create_engine("sqlite:///:memory:")
        with engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE twitch_users (
                    id INTEGER PRIMARY KEY,
                    username VARCHAR,
                    twitch_user_id INTEGER,
                    announce BOOLEAN,
                    announce_msg VARCHAR,
                    profile_pic VARCHAR
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE twitch_settings (
                    id INTEGER PRIMARY KEY,
                    announcement_channel INTEGER,
                    loop_length INTEGER,
                    delete_message_on_stream_end BOOLEAN
                )
                """
            )

            migrate_schema(connection)
            user_columns = {
                item["name"] for item in inspect(connection).get_columns("twitch_users")
            }
            settings_columns = {
                item["name"]
                for item in inspect(connection).get_columns("twitch_settings")
            }
            tables = set(inspect(connection).get_table_names())

        self.assertTrue({"guild_id", "display_name"} <= user_columns)
        self.assertTrue(
            {
                "guild_id",
                "stream_list_enabled",
                "stream_list_message_id",
                "stream_list_color",
                "stream_list_message",
            }
            <= settings_columns
        )
        self.assertIn("guild_staff_roles", tables)
        self.assertIn("twitch_category_filters", tables)
        engine.dispose()


class LegacyAssignmentTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_rows_are_assigned_to_the_configured_channel_guild(self):
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                """
                CREATE TABLE twitch_users (
                    id INTEGER PRIMARY KEY,
                    username VARCHAR,
                    twitch_user_id INTEGER,
                    announce BOOLEAN,
                    announce_msg VARCHAR,
                    profile_pic VARCHAR
                )
                """
            )
            await connection.exec_driver_sql(
                """
                CREATE TABLE twitch_settings (
                    id INTEGER PRIMARY KEY,
                    announcement_channel INTEGER,
                    loop_length INTEGER,
                    delete_message_on_stream_end BOOLEAN
                )
                """
            )
            await connection.run_sync(migrate_schema)
            await connection.exec_driver_sql(
                """
                INSERT INTO twitch_users
                    (username, twitch_user_id, announce, profile_pic)
                VALUES ('legacy_user', 123, 1, 'https://example.com/p.png')
                """
            )
            await connection.exec_driver_sql(
                """
                INSERT INTO twitch_settings
                    (announcement_channel, loop_length, delete_message_on_stream_end)
                VALUES (555, 1, 1)
                """
            )

        sessions = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )
        bot = SimpleNamespace(
            get_channel=lambda channel_id: SimpleNamespace(
                guild=SimpleNamespace(id=777)
            )
        )

        await assign_legacy_stream_data(bot, sessions)

        async with sessions() as session:
            user = (
                await session.execute(select(TwitchUser))
            ).scalars().one()
            settings = (
                await session.execute(select(TwitchSettings))
            ).scalars().one()

        self.assertEqual(user.guild_id, 777)
        self.assertEqual(settings.guild_id, 777)
        self.assertFalse(settings.stream_list_enabled)
        self.assertEqual(settings.stream_list_color, STREAM_LIST_COLOR)
        self.assertIsNone(settings.stream_list_message)
        await engine.dispose()


if __name__ == "__main__":
    unittest.main()
