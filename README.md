# StreamAnnounce

A multi-guild Discord bot that polls Twitch once per minute and posts
live-stream announcements. Every guild has its own tracked streamers, stream
channel, permanent stream directory, and welcome-message settings.

## Stream directories

Each configured stream channel can contain one permanent directory embed,
modeled after a simple name-and-URL list. It is disabled by default; run
`/nc_toggle_stream_list` after setting the channel to create it. Once enabled, it
is automatically edited whenever a streamer is added or removed.

- `/nc_stream_list` shows the exact directory embed privately to any member.
- `/nc_toggle_stream_list` enables or disables the permanent channel message.
- `/nc_set_stream_channel` selects a channel and disables its directory by default.
- `/nc_set_stream_color color:#7C3AED` changes the directory accent color. Omit
  `color` to restore the default.
- `/nc_set_stream_message message:Welcome to {server}!` changes the message above
  the stream links. The `{server}` placeholder inserts the server name, and
  `\n` inserts a new line so Discord Markdown lists can be entered through the
  single-line command field. Omit `message` to restore the default.
- `/nc_add_streamer` accepts a Twitch username and the custom display name shown
  in the directory.
- `/nc_remove_streamer` only affects the current guild.

Directory color and message settings are stored separately for every guild.
Changing either setting immediately updates the permanent directory when it is
enabled, and `/nc_stream_list` uses the same customized appearance.

## Twitch category filters

Category filters are guild-specific allowlists. With no filters configured, all
live categories are announced.

- `/nc_category_filter category:<name>` adds an allowed category.
- Use its `Remove` action to remove an allowed category.
- `/nc_category_filters` privately lists the current allowlist.

Category matching is case-insensitive but otherwise uses the Twitch category
name, such as `Just Chatting` or `Star Wars Battlefront II`. If a live streamer
switches to a category that is not allowed, their live announcement is removed
on the next poll.

Server members with **Manage Server** permission can configure the bot in any
guild and manage that guild's delegated bot staff roles:

- `/nc_add_staff_role` grants a role access to stream and welcome configuration.
- `/nc_remove_staff_role` removes that access.
- `/nc_staff_roles` privately lists the configured roles.

Staff roles are stored independently for each guild. Only members with
**Manage Server** can change this list. Slash commands are registered globally
so they are available in every guild where the bot is installed.

When upgrading from the original single-guild version, the bot adds the new
database columns automatically. Existing streamers are assigned to the guild
that owns the previously configured announcement channel.

## Member join and leave tools

Run `/nc_set_welcome`, select a text channel, and enter a message. The joining
member is always pinged. Templates support:

- `{user}` — the member mention
- `{username}` — the member's display name
- `{server}` — the server name
- `{member_count}` — the server's current member count

Use `/nc_welcome_settings` to view the configuration and
`/nc_disable_welcome` to turn the feature off.

- `/nc_set_auto_role role:@Member` gives every new non-bot member that role.
  Omit `role` to disable auto-role. The bot's role must sit above the selected
  role and have **Manage Roles** permission.
- `/nc_toggle_leave_messages channel:#member-log` enables departure messages in
  that channel; run it again to disable them.

## Reliability

Temporary Twitch, Discord, database, and DNS failures are logged and retried.
The poller contains failures within a single iteration, so one outage or one
malformed user cannot permanently stop all announcements.

For production, run the bot as a systemd service. The service restarts the
whole process if it ever exits for a reason the in-process reconnect logic
cannot recover from.

## Install

Requires Python 3.10 or newer.

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in the values.

## Run locally

```bash
bash run.sh
```

`run.sh` starts the bot with `nohup`, redirects output to `bot.log`, and writes
the process ID to `bot.pid`. You can safely close the SSH terminal after it
reports that the bot started. Running the script again will detect the existing
process instead of starting a duplicate.

Follow the standalone log with:

```bash
tail -f bot.log
```

## Install as a Linux service

Review the user and paths in `deploy/streamannounce.service`, then:

```bash
sudo cp deploy/streamannounce.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now streamannounce
sudo systemctl status streamannounce
```

Follow logs with:

```bash
journalctl -u streamannounce -f
```
