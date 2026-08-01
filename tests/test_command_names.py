import unittest

from cogs.owner import OwnerCog
from cogs.staff_cog import StaffCog
from cogs.twitch_cog import TwitchCog
from cogs.welcome_cog import WelcomeCog


class CommandNamingTests(unittest.TestCase):
    def test_every_command_uses_nomcarver_prefix_without_twitch(self):
        commands = [
            TwitchCog.clear_live_notis,
            TwitchCog.remove_streamer,
            TwitchCog.add_streamer,
            TwitchCog.stream_list,
            TwitchCog.streamers,
            TwitchCog.set_announce_channel,
            TwitchCog.toggle_stream_list,
            TwitchCog.set_stream_color,
            TwitchCog.set_stream_message,
            TwitchCog.category_filter,
            TwitchCog.category_filters,
            WelcomeCog.set_welcome,
            WelcomeCog.disable_welcome,
            WelcomeCog.set_auto_role,
            WelcomeCog.toggle_leave_messages,
            WelcomeCog.welcome_settings,
            StaffCog.add_staff_role,
            StaffCog.remove_staff_role,
            StaffCog.staff_roles,
            OwnerCog.reload_extension,
            OwnerCog.unload_extension,
            OwnerCog.load_extension,
        ]

        names = [command.name for command in commands]
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertTrue(name.startswith("nc_"), name)
            self.assertNotIn("twitch", name)


if __name__ == "__main__":
    unittest.main()
