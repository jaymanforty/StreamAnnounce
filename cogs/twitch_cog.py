import asyncio
import logging
import os
from time import monotonic

import aiohttp
import disnake
from disnake import Embed, TextChannel
from disnake.ext import commands, tasks
from sqlalchemy.exc import SQLAlchemyError

from checks import is_guild_staff
from db import (
    DB,
    TwitchCategoryFilter,
    TwitchSettings,
    TwitchUser,
    async_session,
    normalize_category_name,
)
from extensions import ACI


TWITCH_CLIENT_ID = os.getenv("TWITCH_CLIENT_ID")
TWITCH_CLIENT_SECRET = os.getenv("TWITCH_CLIENT_SECRET")
TWITCH_API_URL = "https://api.twitch.tv/helix"
TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30, connect=10)
TOKEN_REFRESH_BUFFER_SECONDS = 60
STREAM_LIST_COLOR = 0x4AA3FF
STREAM_LIST_DESCRIPTION_LIMIT = 4096
STREAM_LIST_MESSAGE_LIMIT = 1500
DEFAULT_STREAM_LIST_MESSAGE = (
    "This is the stream directory for **{server}**.\n"
    "Follow these channels so you're notified when they go live!"
)
STREAM_DISPLAY_NAME_LIMIT = 100
TWITCH_CATEGORY_NAME_LIMIT = 100


class TwitchCog(commands.Cog):
    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot
        # (guild_id, username) -> channel/message IDs and last stream details.
        self.live_notifications: dict[tuple[int, str], dict] = {}
        self._stream_list_locks: dict[int, asyncio.Lock] = {}
        self._database_ready = asyncio.Event()
        self._http_session: aiohttp.ClientSession | None = None
        self._oauth_token: str | None = None
        self._oauth_expires_at = 0.0
        self._consecutive_poll_failures = 0
        self.check_live_status.start()

    def cog_unload(self) -> None:
        self.check_live_status.cancel()
        if self._http_session and not self._http_session.closed:
            asyncio.create_task(self._http_session.close())

    @staticmethod
    def notification_key(guild_id: int, username: str) -> tuple[int, str]:
        return guild_id, username.lower()

    @staticmethod
    def category_is_allowed(
        category_name: str | None, allowed_category_keys: set[str]
    ) -> bool:
        """An empty allowlist permits everything; otherwise require an exact match."""
        if not allowed_category_keys:
            return True
        if not category_name:
            return False
        return normalize_category_name(category_name) in allowed_category_keys

    @staticmethod
    def parse_stream_list_color(color: str) -> int:
        """Parse a six-digit RGB hex color accepted with # or 0x prefixes."""
        normalized = color.strip().lower()
        if normalized.startswith("#"):
            normalized = normalized[1:]
        elif normalized.startswith("0x"):
            normalized = normalized[2:]

        if len(normalized) != 6:
            raise ValueError("Color must contain exactly six hexadecimal digits")
        try:
            return int(normalized, 16)
        except ValueError as exc:
            raise ValueError("Color contains non-hexadecimal characters") from exc

    @staticmethod
    def format_stream_list_message_input(message: str) -> str:
        """Convert slash-command newline markers into real embed line breaks."""
        return message.replace("\\n", "\n").strip()

    async def get_http_session(self) -> aiohttp.ClientSession:
        if self._http_session is None or self._http_session.closed:
            self._http_session = aiohttp.ClientSession(timeout=HTTP_TIMEOUT)
        return self._http_session

    async def get_oauth_token(self, *, force_refresh: bool = False) -> str:
        if (
            not force_refresh
            and self._oauth_token
            and monotonic() < self._oauth_expires_at
        ):
            return self._oauth_token

        session = await self.get_http_session()
        payload = {
            "client_id": TWITCH_CLIENT_ID,
            "client_secret": TWITCH_CLIENT_SECRET,
            "grant_type": "client_credentials",
        }
        async with session.post(TWITCH_TOKEN_URL, data=payload) as response:
            response.raise_for_status()
            data = await response.json()

        token = data.get("access_token")
        if not token:
            raise RuntimeError("Twitch token response did not include an access token")

        expires_in = max(0, int(data.get("expires_in", 0)))
        self._oauth_token = token
        self._oauth_expires_at = monotonic() + max(
            0, expires_in - TOKEN_REFRESH_BUFFER_SECONDS
        )
        return token

    async def twitch_api_get(
        self, path: str, *, params: list[tuple[str, str]]
    ) -> dict:
        """Call Twitch once, refreshing an expired token after a 401 response."""
        session = await self.get_http_session()
        for attempt in range(2):
            token = await self.get_oauth_token(force_refresh=attempt > 0)
            headers = {
                "Client-ID": TWITCH_CLIENT_ID,
                "Authorization": f"Bearer {token}",
            }
            async with session.get(
                f"{TWITCH_API_URL}/{path}", headers=headers, params=params
            ) as response:
                if response.status == 401 and attempt == 0:
                    continue
                response.raise_for_status()
                return await response.json()

        raise RuntimeError("Twitch authentication failed after refreshing the token")

    async def lookup_twitch_user(self, username: str) -> dict:
        data = await self.twitch_api_get("users", params=[("login", username)])
        users = data.get("data", [])
        if not users:
            raise ValueError(f"Twitch user {username!r} was not found")
        return users[0]

    async def get_live_streams(self, twitch_users: list[TwitchUser]) -> dict[str, dict]:
        """Fetch each unique Twitch account once, even when several guilds track it."""
        user_ids = list(
            dict.fromkeys(str(user.twitch_user_id) for user in twitch_users)
        )
        live_streams: dict[str, dict] = {}
        for start in range(0, len(user_ids), 100):
            params = [("user_id", user_id) for user_id in user_ids[start : start + 100]]
            data = await self.twitch_api_get("streams", params=params)
            for stream in data.get("data", []):
                login = stream.get("user_login")
                if login:
                    live_streams[login.lower()] = stream
        return live_streams

    @staticmethod
    def build_stream_signature(data: dict) -> tuple:
        return (
            data.get("title"),
            data.get("game_name"),
            data.get("viewer_count"),
            data.get("thumbnail_url"),
        )

    @staticmethod
    def build_stream_list_embed(
        guild_name: str,
        twitch_users: list[TwitchUser],
        *,
        intro_message: str | None = None,
        color: int = STREAM_LIST_COLOR,
    ) -> Embed:
        """Build the shared permanent/ephemeral stream-directory embed."""
        safe_guild_name = disnake.utils.escape_markdown(guild_name)
        intro = (
            (intro_message or DEFAULT_STREAM_LIST_MESSAGE)
            .replace("{server}", safe_guild_name)
            .strip()
            + "\n\n"
        )

        entries = [
            (
                f"**{disnake.utils.escape_markdown(user.stream_display_name)}:**\n"
                f"https://www.twitch.tv/{user.username}"
            )
            for user in twitch_users
        ]
        if not entries:
            entries = ["No streams have been added yet."]

        description = intro
        omitted = 0
        for index, entry in enumerate(entries):
            separator = "" if description.endswith("\n") else "\n"
            candidate = f"{description}{separator}{entry}"
            if len(candidate) > STREAM_LIST_DESCRIPTION_LIMIT:
                omitted = len(entries) - index
                break
            description = candidate

        embed = Embed(
            title=f"List of {guild_name} Streams!"[:256],
            description=description,
            color=color,
        )
        if omitted:
            embed.set_footer(text=f"{omitted} additional stream(s) could not fit.")
        return embed

    async def get_announcement_channel(
        self, channel_id: int
    ) -> disnake.TextChannel | None:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (disnake.NotFound, disnake.Forbidden, disnake.HTTPException) as exc:
                logging.warning(
                    "Could not fetch announcement channel %s: %s", channel_id, exc
                )
                return None

        if not isinstance(channel, disnake.TextChannel):
            logging.warning("Announcement channel %s is not a text channel", channel_id)
            return None
        return channel

    async def safe_delete_message_by_id(
        self, channel_id: int, message_id: int
    ) -> bool:
        channel = await self.get_announcement_channel(channel_id)
        if not channel:
            return False
        try:
            message = await channel.fetch_message(message_id)
            await message.delete()
            return True
        except disnake.NotFound:
            return True
        except disnake.Forbidden:
            logging.warning("Missing permission to delete message %s", message_id)
        except disnake.HTTPException as exc:
            logging.warning("Could not delete message %s: %s", message_id, exc)
        return False

    async def fetch_tracked_message(
        self, guild_id: int, username: str
    ) -> disnake.Message | None:
        key = self.notification_key(guild_id, username)
        info = self.live_notifications.get(key)
        if not info:
            return None

        channel = await self.get_announcement_channel(info["channel_id"])
        if not channel:
            return None
        try:
            return await channel.fetch_message(info["message_id"])
        except disnake.NotFound:
            self.live_notifications.pop(key, None)
        except disnake.Forbidden:
            logging.warning(
                "Missing permission to fetch live message %s", info["message_id"]
            )
        except disnake.HTTPException as exc:
            logging.warning(
                "Could not fetch live message %s: %s", info["message_id"], exc
            )
        return None

    async def safe_edit_message(
        self, message: disnake.Message, *, embed: disnake.Embed
    ) -> bool:
        try:
            await message.edit(embed=embed)
            return True
        except disnake.NotFound:
            logging.info("Message %s was deleted before it could be edited", message.id)
        except disnake.Forbidden:
            logging.warning("Missing permission to edit message %s", message.id)
        except disnake.HTTPException as exc:
            logging.warning("Could not edit message %s: %s", message.id, exc)
        return False

    async def update_live_notification_if_needed(
        self,
        guild_id: int,
        username: str,
        stream_data: dict,
        color: int = STREAM_LIST_COLOR,
    ) -> None:
        key = self.notification_key(guild_id, username)
        tracked = self.live_notifications.get(key)
        if not tracked:
            return

        new_signature = self.build_stream_signature(stream_data)
        if (
            tracked.get("stream_signature") == new_signature
            and tracked.get("embed_color") == color
        ):
            return

        message = await self.fetch_tracked_message(guild_id, username)
        if message and await self.safe_edit_message(
            message, embed=self.build_live_embed(stream_data, color=color)
        ):
            tracked["stream_signature"] = new_signature
            tracked["embed_color"] = color

    async def send_live_notification(
        self,
        twitch_user: TwitchUser,
        stream_data: dict,
        settings: TwitchSettings,
    ) -> None:
        username = twitch_user.username.lower()
        stream_data["profile_image_url"] = twitch_user.profile_pic
        channel = await self.get_announcement_channel(settings.announcement_channel)
        if not channel:
            return

        try:
            message = await channel.send(
                twitch_user.display_announce_msg,
                embed=self.build_live_embed(
                    stream_data,
                    color=settings.stream_list_color,
                ),
            )
        except disnake.HTTPException as exc:
            logging.warning(
                "Could not announce %s in guild %s; retrying next poll: %s",
                username,
                twitch_user.guild_id,
                exc,
            )
            return

        key = self.notification_key(twitch_user.guild_id, username)
        self.live_notifications[key] = {
            "channel_id": channel.id,
            "message_id": message.id,
            "stream_signature": self.build_stream_signature(stream_data),
            "embed_color": settings.stream_list_color,
        }
        logging.info(
            "Posted live notification for %s in guild %s",
            username,
            twitch_user.guild_id,
        )

    async def delete_live_notification(self, guild_id: int, username: str) -> None:
        key = self.notification_key(guild_id, username)
        info = self.live_notifications.get(key)
        if info:
            await self.safe_delete_message_by_id(
                info["channel_id"], info["message_id"]
            )
        self.live_notifications.pop(key, None)

    @staticmethod
    def build_live_embed(
        data: dict, *, color: int = STREAM_LIST_COLOR
    ) -> Embed:
        """Build an embed for a live stream."""
        url = f"https://www.twitch.tv/{data['user_login']}"
        name = data["user_name"]
        title = data["title"] or name
        game = data["game_name"] or "Not set"
        thumbnail = data["thumbnail_url"]

        embed = Embed(url=url, color=color)
        embed.add_field(
            name=f"{name} is live on Twitch!",
            value=f"[{title}]({url})",
            inline=False,
        )
        embed.add_field(name="Game", value=game, inline=True)
        embed.add_field(name="Viewers", value=data["viewer_count"], inline=True)
        embed.set_thumbnail(data["profile_image_url"])
        embed.set_image(thumbnail.format(width=1920, height=1080))
        return embed

    async def set_stream_list_message_id(
        self, guild_id: int, message_id: int | None
    ) -> None:
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_twitch_settings(guild_id)
                if settings:
                    settings.stream_list_message_id = message_id

    async def sync_stream_list_message(self, guild_id: int) -> None:
        """Create or edit the one permanent stream-directory message for a guild."""
        lock = self._stream_list_locks.setdefault(guild_id, asyncio.Lock())
        async with lock:
            async with async_session() as session:
                db = DB(session)
                settings = await db.get_twitch_settings(guild_id)
                twitch_users = await db.get_twitch_users(guild_id)

            if not settings:
                return

            if not settings.stream_list_enabled:
                if settings.stream_list_message_id and await self.safe_delete_message_by_id(
                    settings.announcement_channel,
                    settings.stream_list_message_id,
                ):
                    await self.set_stream_list_message_id(guild_id, None)
                return

            guild = self.bot.get_guild(guild_id)
            if guild is None:
                logging.warning("Could not sync stream list for unavailable guild %s", guild_id)
                return

            channel = await self.get_announcement_channel(
                settings.announcement_channel
            )
            if not channel:
                return

            embed = self.build_stream_list_embed(
                guild.name,
                twitch_users,
                intro_message=settings.stream_list_message,
                color=settings.stream_list_color,
            )
            message = None
            if settings.stream_list_message_id:
                try:
                    message = await channel.fetch_message(
                        settings.stream_list_message_id
                    )
                except disnake.NotFound:
                    message = None
                except disnake.Forbidden:
                    logging.warning(
                        "Missing permission to fetch the stream list in guild %s",
                        guild_id,
                    )
                    return
                except disnake.HTTPException as exc:
                    logging.warning(
                        "Could not fetch the stream list in guild %s: %s",
                        guild_id,
                        exc,
                    )
                    return

            try:
                if message:
                    await message.edit(content=None, embed=embed)
                else:
                    message = await channel.send(embed=embed)
                    await self.set_stream_list_message_id(guild_id, message.id)
                    logging.info(
                        "Created permanent stream list in guild %s", guild_id
                    )
            except disnake.Forbidden:
                logging.warning(
                    "Missing permission to maintain stream list in guild %s", guild_id
                )
            except disnake.HTTPException as exc:
                logging.warning(
                    "Could not maintain stream list in guild %s: %s", guild_id, exc
                )

    @commands.Cog.listener()
    async def on_db_ready(self) -> None:
        try:
            async with async_session() as session:
                db = DB(session)
                settings_rows = await db.get_all_twitch_settings()
            for settings in settings_rows:
                if settings.stream_list_enabled:
                    await self.sync_stream_list_message(settings.guild_id)
        finally:
            # Polling starts only after permanent directory messages have had
            # the first opportunity to sync.
            self._database_ready.set()

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_clear_live")
    async def clear_live_notis(self, ctx: ACI) -> None:
        """Clear this server's live notifications; live streams will post again."""
        keys = [
            key for key in self.live_notifications if key[0] == ctx.guild.id
        ]
        for guild_id, username in keys:
            await self.delete_live_notification(guild_id, username)
        await ctx.quick_embed(
            "This server's live notifications have been deleted.", ephemeral=True
        )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_remove_streamer")
    async def remove_streamer(self, ctx: ACI, username: str) -> None:
        """Delete a Twitch user from this server."""
        normalized_username = username.lower()
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                twitch_user = await db.get_twitch_user(
                    ctx.guild.id, normalized_username
                )
                if not twitch_user:
                    await ctx.quick_embed(
                        f"Cannot find Twitch user {username} in this server.",
                        ephemeral=True,
                    )
                    return
                await db.delete(twitch_user)

        await self.delete_live_notification(ctx.guild.id, normalized_username)
        await self.sync_stream_list_message(ctx.guild.id)
        await ctx.quick_embed(
            f"{username} was removed from this server.", ephemeral=True
        )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_add_streamer")
    async def add_streamer(
        self,
        ctx: ACI,
        username: str,
        display_name: str,
        announce_msg: str = None,
    ) -> None:
        """Add a Twitch user with a custom directory display name."""
        display_name = display_name.strip()
        if not display_name:
            await ctx.quick_embed(
                "The display name cannot be empty.", ephemeral=True
            )
            return
        if len(display_name) > STREAM_DISPLAY_NAME_LIMIT:
            await ctx.quick_embed(
                (
                    "The display name must be "
                    f"{STREAM_DISPLAY_NAME_LIMIT} characters or fewer."
                ),
                ephemeral=True,
            )
            return

        twitch_user_data = await self.lookup_twitch_user(username)
        normalized_username = twitch_user_data["login"].lower()

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                existing = await db.get_twitch_user(
                    ctx.guild.id, normalized_username
                )
                if existing:
                    await ctx.quick_embed(
                        f"{twitch_user_data['display_name']} is already in this server's list.",
                        ephemeral=True,
                    )
                    return

                await db.add(
                        TwitchUser(
                            guild_id=ctx.guild.id,
                            username=normalized_username,
                            display_name=display_name,
                            twitch_user_id=twitch_user_data["id"],
                        announce=True,
                        announce_msg=announce_msg,
                        profile_pic=twitch_user_data["profile_image_url"],
                    )
                )

        await self.sync_stream_list_message(ctx.guild.id)
        await ctx.quick_embed(
            (
                f"{display_name} (`{normalized_username}`) streams will now "
                "be announced in this server!"
            ),
            ephemeral=True,
        )

    async def send_stream_list_ephemeral(self, ctx: ACI) -> None:
        async with async_session() as session:
            db = DB(session)
            twitch_users = await db.get_twitch_users(ctx.guild.id)
            settings = await db.get_twitch_settings(ctx.guild.id)
        embed = self.build_stream_list_embed(
            ctx.guild.name,
            twitch_users,
            intro_message=settings.stream_list_message if settings else None,
            color=settings.stream_list_color if settings else STREAM_LIST_COLOR,
        )
        await ctx.send(embed=embed, ephemeral=True)

    @commands.guild_only()
    @commands.slash_command(name="nc_stream_list")
    async def stream_list(self, ctx: ACI) -> None:
        """Show this server's stream directory privately."""
        await self.send_stream_list_ephemeral(ctx)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_streamers")
    async def streamers(self, ctx: ACI) -> None:
        """Show this server's stream directory privately."""
        await self.send_stream_list_ephemeral(ctx)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_set_stream_channel")
    async def set_announce_channel(self, ctx: ACI, channel: TextChannel) -> None:
        """Set this server's stream announcement channel."""
        old_channel_id = None
        old_message_id = None

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_twitch_settings(ctx.guild.id)
                if not settings:
                    await db.add(
                        TwitchSettings(
                            guild_id=ctx.guild.id,
                            announcement_channel=channel.id,
                            loop_length=1,
                            delete_message_on_stream_end=True,
                            stream_list_enabled=False,
                        )
                    )
                else:
                    old_channel_id = settings.announcement_channel
                    old_message_id = settings.stream_list_message_id
                    settings.announcement_channel = channel.id
                    settings.stream_list_enabled = False
                    settings.stream_list_message_id = None

        if old_channel_id and old_message_id:
            await self.safe_delete_message_by_id(old_channel_id, old_message_id)

        await ctx.quick_embed(
            (
                f"Set {channel.mention} as this server's stream channel. "
                "The permanent stream list is disabled; use "
                "`/nc_toggle_stream_list` to enable it."
            ),
            ephemeral=True,
        )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_toggle_stream_list")
    async def toggle_stream_list(self, ctx: ACI) -> None:
        """Toggle this server's permanent stream-directory embed."""
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_twitch_settings(ctx.guild.id)
                if not settings:
                    await ctx.quick_embed(
                        (
                            "Set a stream channel with "
                            "`/nc_set_stream_channel` first."
                        ),
                        ephemeral=True,
                    )
                    return
                settings.stream_list_enabled = not settings.stream_list_enabled
                enabled = settings.stream_list_enabled

        await self.sync_stream_list_message(ctx.guild.id)
        state = "enabled" if enabled else "disabled"
        await ctx.quick_embed(
            f"The permanent stream list is now **{state}**.", ephemeral=True
        )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_set_stream_color")
    async def set_stream_color(
        self, ctx: ACI, color: str = None
    ) -> None:
        """Set the stream-directory accent color, or omit it to reset."""
        if color is None:
            parsed_color = STREAM_LIST_COLOR
            response = (
                f"Reset the stream-directory color to `#{STREAM_LIST_COLOR:06X}`."
            )
        else:
            try:
                parsed_color = self.parse_stream_list_color(color)
            except ValueError:
                await ctx.quick_embed(
                    "Enter a six-digit hex color such as `#4AA3FF`.",
                    ephemeral=True,
                )
                return
            response = f"Set the stream-directory color to `#{parsed_color:06X}`."

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_twitch_settings(ctx.guild.id)
                if not settings:
                    await ctx.quick_embed(
                        (
                            "Set a stream channel with "
                            "`/nc_set_stream_channel` first."
                        ),
                        ephemeral=True,
                    )
                    return
                settings.stream_list_color = parsed_color
                enabled = settings.stream_list_enabled

        if enabled:
            await self.sync_stream_list_message(ctx.guild.id)
        await ctx.quick_embed(response, ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_set_stream_message")
    async def set_stream_message(
        self, ctx: ACI, message: str = None
    ) -> None:
        """Set the message above stream links, or omit it to reset."""
        if message is None:
            stored_message = None
            response = "Reset the stream-directory message to the default."
        else:
            stored_message = self.format_stream_list_message_input(message)
            if not stored_message:
                await ctx.quick_embed(
                    "The stream-directory message cannot be empty.",
                    ephemeral=True,
                )
                return
            if len(stored_message) > STREAM_LIST_MESSAGE_LIMIT:
                await ctx.quick_embed(
                    (
                        "The stream-directory message must be "
                        f"{STREAM_LIST_MESSAGE_LIMIT} characters or fewer."
                    ),
                    ephemeral=True,
                )
                return
            response = (
                "Updated the stream-directory message. Use `{server}` for the "
                "server name and `\\n` for a new line."
            )

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_twitch_settings(ctx.guild.id)
                if not settings:
                    await ctx.quick_embed(
                        (
                            "Set a stream channel with "
                            "`/nc_set_stream_channel` first."
                        ),
                        ephemeral=True,
                    )
                    return
                settings.stream_list_message = stored_message
                enabled = settings.stream_list_enabled

        if enabled:
            await self.sync_stream_list_message(ctx.guild.id)
        await ctx.quick_embed(response, ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_category_filter")
    async def category_filter(
        self,
        ctx: ACI,
        category: str,
        action: str = commands.Param(
            default="add",
            choices={"Add": "add", "Remove": "remove"},
        ),
    ) -> None:
        """Add or remove an allowed Twitch category for this guild."""
        category_name = " ".join(category.split())
        if not category_name:
            await ctx.quick_embed(
                "The Twitch category cannot be empty.", ephemeral=True
            )
            return
        if len(category_name) > TWITCH_CATEGORY_NAME_LIMIT:
            await ctx.quick_embed(
                (
                    "The Twitch category must be "
                    f"{TWITCH_CATEGORY_NAME_LIMIT} characters or fewer."
                ),
                ephemeral=True,
            )
            return

        category_key = normalize_category_name(category_name)
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                existing = await db.get_twitch_category_filter(
                    ctx.guild.id, category_key
                )

                if action == "remove":
                    if not existing:
                        await ctx.quick_embed(
                            f"**{category_name}** is not in this server's filter.",
                            ephemeral=True,
                        )
                        return
                    await db.delete(existing)
                    response = (
                        f"Removed **{existing.category_name}** from this server's "
                        "Twitch category filter."
                    )
                else:
                    if existing:
                        await ctx.quick_embed(
                            (
                                f"**{existing.category_name}** is already in this "
                                "server's filter."
                            ),
                            ephemeral=True,
                        )
                        return
                    await db.add(
                        TwitchCategoryFilter(
                            guild_id=ctx.guild.id,
                            category_key=category_key,
                            category_name=category_name,
                        )
                    )
                    response = (
                        f"Added **{category_name}**. Only configured Twitch "
                        "categories will now be announced in this server."
                    )

        await ctx.quick_embed(response, ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_category_filters")
    async def category_filters(self, ctx: ACI) -> None:
        """Show this guild's allowed Twitch categories."""
        async with async_session() as session:
            db = DB(session)
            category_filters = await db.get_twitch_category_filters(ctx.guild.id)

        if not category_filters:
            await ctx.quick_embed(
                "No category filter is configured; all Twitch categories are allowed.",
                ephemeral=True,
            )
            return

        categories = "\n".join(
            f"- {category_filter.category_name}"
            for category_filter in category_filters
        )
        await ctx.quick_embed(
            "**Allowed Twitch categories:**\n" + categories,
            ephemeral=True,
        )

    async def poll_once(self) -> None:
        async with async_session() as session:
            db = DB(session)
            twitch_users = await db.get_twitch_users()
            settings_rows = await db.get_all_twitch_settings()
            category_filter_rows = await db.get_all_twitch_category_filters()

        settings_by_guild = {
            settings.guild_id: settings for settings in settings_rows
        }
        category_keys_by_guild: dict[int, set[str]] = {}
        for category_filter in category_filter_rows:
            category_keys_by_guild.setdefault(
                category_filter.guild_id, set()
            ).add(category_filter.category_key)

        configured_users = [
            user for user in twitch_users if user.guild_id in settings_by_guild
        ]
        if not configured_users:
            return

        live_streams = await self.get_live_streams(configured_users)
        for user in configured_users:
            username = user.username.lower()
            key = self.notification_key(user.guild_id, username)
            settings = settings_by_guild[user.guild_id]
            try:
                stream_data = live_streams.get(username)
                if stream_data:
                    allowed_category_keys = category_keys_by_guild.get(
                        user.guild_id, set()
                    )
                    if not self.category_is_allowed(
                        stream_data.get("game_name"), allowed_category_keys
                    ):
                        if key in self.live_notifications:
                            await self.delete_live_notification(
                                user.guild_id, username
                            )
                        continue

                    stream_data["profile_image_url"] = user.profile_pic
                    if key not in self.live_notifications:
                        await self.send_live_notification(
                            user, stream_data, settings
                        )
                    else:
                        await self.update_live_notification_if_needed(
                            user.guild_id,
                            username,
                            stream_data,
                            color=settings.stream_list_color,
                        )
                elif key in self.live_notifications:
                    await self.delete_live_notification(user.guild_id, username)
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception(
                    "Could not process Twitch user %s in guild %s",
                    username,
                    user.guild_id,
                )

    @tasks.loop(minutes=1, reconnect=True)
    async def check_live_status(self) -> None:
        if not self.bot.is_ready():
            logging.warning("Discord is disconnected; postponing the Twitch poll")
            return

        try:
            await self.poll_once()
        except asyncio.CancelledError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._consecutive_poll_failures += 1
            logging.warning(
                "Twitch poll failed (%s consecutive); retrying next minute: %s",
                self._consecutive_poll_failures,
                exc,
            )
        except SQLAlchemyError:
            self._consecutive_poll_failures += 1
            logging.exception(
                "Database error during Twitch poll (%s consecutive); "
                "retrying next minute",
                self._consecutive_poll_failures,
            )
        except Exception:
            self._consecutive_poll_failures += 1
            logging.exception(
                "Unexpected Twitch poll error (%s consecutive); task remains active",
                self._consecutive_poll_failures,
            )
        else:
            if self._consecutive_poll_failures:
                logging.info(
                    "Twitch polling recovered after %s failed attempt(s)",
                    self._consecutive_poll_failures,
                )
            self._consecutive_poll_failures = 0

    @check_live_status.before_loop
    async def before_check_live_status(self) -> None:
        await self.bot.wait_until_ready()
        await self._database_ready.wait()

    @check_live_status.error
    async def check_live_status_error(self, error: BaseException) -> None:
        logging.critical("Twitch polling task stopped unexpectedly", exc_info=error)


def setup(bot):
    bot.add_cog(TwitchCog(bot))
