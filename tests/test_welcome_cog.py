import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("STAFF_ROLE", "1")

from cogs.welcome_cog import WelcomeCog


def make_member(
    *,
    mention: str = "<@42>",
    display_name: str = "Jordan",
    guild_name: str = "Stream Club",
    member_count: int = 25,
):
    guild = SimpleNamespace(name=guild_name, member_count=member_count)
    return SimpleNamespace(
        mention=mention,
        display_name=display_name,
        guild=guild,
    )


class WelcomeMessageTests(unittest.TestCase):
    def test_replaces_all_supported_placeholders(self):
        member = make_member()

        message = WelcomeCog.render_welcome_message(
            "{user} joined {server}! Member #{member_count}. Hi {username}.",
            member,
        )

        self.assertEqual(
            message,
            "<@42> joined Stream Club! Member #25. Hi Jordan.",
        )

    def test_always_mentions_the_joining_member(self):
        member = make_member()

        message = WelcomeCog.render_welcome_message(
            "Welcome to {server}, {username}!",
            member,
        )

        self.assertEqual(message, "<@42> Welcome to Stream Club, Jordan!")

    def test_unknown_placeholders_are_left_unchanged(self):
        member = make_member()

        message = WelcomeCog.render_welcome_message(
            "{user} has {unknown} data",
            member,
        )

        self.assertEqual(message, "<@42> has {unknown} data")


if __name__ == "__main__":
    unittest.main()
