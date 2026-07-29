# StreamAnnounce

A multi-guild Discord bot that polls Twitch once per minute and posts
live-stream announcements. Every guild has its own tracked streamers, stream
channel, permanent stream directory, and welcome-message settings.

## Stream directories

Each configured stream channel can contain one permanent directory embed,
modeled after a simple name-and-URL list. It is created when
`/set_announce_channel` is run and automatically edited whenever a streamer is
added or removed.

- `/stream_list` shows the exact directory embed privately to any member.
- `/toggle_stream_list` enables or disables the permanent channel message.
- `/set_announce_channel` moves announcements and the directory to a channel.
- `/add_twitch_user` and `/del_twitch_user` only affect the current guild.

Server members with **Manage Server** permission can configure the bot in any
guild. The original `STAFF_ROLE` remains supported for backward compatibility.
Slash commands are registered globally so they are available in every guild
where the bot is installed.

When upgrading from the original single-guild version, the bot adds the new
database columns automatically. Existing streamers are assigned to the guild
that owns the previously configured announcement channel.

## Welcome messages

Run `/set_welcome`, select a text channel, and enter a message. The joining
member is always pinged. Templates support:

- `{user}` — the member mention
- `{username}` — the member's display name
- `{server}` — the server name
- `{member_count}` — the server's current member count

Use `/welcome_settings` to view the configuration and `/disable_welcome` to
turn the feature off.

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

`run.sh` intentionally stays in the foreground so a process manager can
observe and restart it.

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
