import unittest
import inspect
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from cogs.twitch_cog import TwitchCog


def make_cog(*, ready: bool = True) -> TwitchCog:
    cog = object.__new__(TwitchCog)
    cog.bot = Mock()
    cog.bot.is_ready.return_value = ready
    cog.live_notifications = {}
    cog._http_session = None
    cog._oauth_token = None
    cog._oauth_expires_at = 0.0
    cog._consecutive_poll_failures = 0
    return cog


class PollLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_unexpected_error_does_not_escape_or_stop_future_polls(self):
        cog = make_cog()
        cog.poll_once = AsyncMock(
            side_effect=[RuntimeError("temporary failure"), None]
        )

        await TwitchCog.check_live_status.coro(cog)
        self.assertEqual(cog._consecutive_poll_failures, 1)

        await TwitchCog.check_live_status.coro(cog)
        self.assertEqual(cog._consecutive_poll_failures, 0)
        self.assertEqual(cog.poll_once.await_count, 2)

    async def test_poll_is_postponed_while_discord_is_disconnected(self):
        cog = make_cog(ready=False)
        cog.poll_once = AsyncMock()

        await TwitchCog.check_live_status.coro(cog)

        cog.poll_once.assert_not_awaited()


class StreamSignatureTests(unittest.TestCase):
    def test_signature_only_contains_visible_changing_fields(self):
        data = {
            "title": "Building a bot",
            "game_name": "Science & Technology",
            "viewer_count": 12,
            "thumbnail_url": "https://example/{width}x{height}.jpg",
            "started_at": "ignored",
        }

        self.assertEqual(
            TwitchCog.build_stream_signature(data),
            (
                "Building a bot",
                "Science & Technology",
                12,
                "https://example/{width}x{height}.jpg",
            ),
        )


class LiveEmbedTests(unittest.TestCase):
    def test_live_embed_uses_the_guild_stream_color(self):
        embed = TwitchCog.build_live_embed(
            {
                "user_login": "nomcarver",
                "user_name": "NomCarver",
                "title": "Live now",
                "game_name": "Battlefront II",
                "viewer_count": 10,
                "thumbnail_url": "https://example.com/{width}x{height}.jpg",
                "profile_image_url": "https://example.com/profile.jpg",
            },
            color=0x7C3AED,
        )

        self.assertEqual(embed.colour.value, 0x7C3AED)


class CommandParameterTests(unittest.TestCase):
    def test_add_twitch_user_requires_custom_display_name(self):
        parameters = inspect.signature(
            TwitchCog.add_streamer.callback
        ).parameters

        self.assertIn("display_name", parameters)
        self.assertIs(parameters["display_name"].default, inspect.Parameter.empty)


if __name__ == "__main__":
    unittest.main()
