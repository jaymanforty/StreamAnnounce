import unittest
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


if __name__ == "__main__":
    unittest.main()
