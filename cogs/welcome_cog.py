import logging

import disnake
from disnake.ext import commands

from checks import is_guild_staff
from db import DB, GuildMemberSettings, WelcomeSettings, async_session
from extensions import ACI


DEFAULT_WELCOME_MESSAGE = "Welcome to {server}, {user}!"
MAX_TEMPLATE_LENGTH = 1800


class WelcomeCog(commands.Cog):
    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot

    @staticmethod
    def render_welcome_message(template: str, member: disnake.Member) -> str:
        """Replace supported placeholders without interpreting arbitrary braces."""
        replacements = {
            "{user}": member.mention,
            "{username}": member.display_name,
            "{server}": member.guild.name,
            "{member_count}": str(member.guild.member_count),
        }
        rendered = template
        for placeholder, value in replacements.items():
            rendered = rendered.replace(placeholder, value)

        # The joining member is always pinged, even if the custom template
        # does not contain the {user} placeholder.
        if member.mention not in rendered:
            rendered = f"{member.mention} {rendered}"
        return rendered[:2000]

    @staticmethod
    def can_assign_role(
        guild: disnake.Guild, role: disnake.Role
    ) -> tuple[bool, str]:
        """Return whether the bot can assign a configured auto-role."""
        bot_member = guild.me
        if bot_member is None:
            return False, "The bot member is not available in this server."
        if role.is_default():
            return False, "The @everyone role cannot be assigned."
        if role.managed:
            return False, "Integration-managed roles cannot be assigned."
        if role >= bot_member.top_role:
            return (
                False,
                "Move the bot's role above that role before configuring it.",
            )
        return True, ""

    async def get_text_channel(
        self, guild: disnake.Guild, channel_id: int, *, feature: str
    ) -> disnake.TextChannel | None:
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except (
                disnake.NotFound,
                disnake.Forbidden,
                disnake.HTTPException,
            ) as exc:
                logging.warning(
                    "Could not fetch %s channel %s for guild %s: %s",
                    feature,
                    channel_id,
                    guild.id,
                    exc,
                )
                return None

        if not isinstance(channel, disnake.TextChannel):
            logging.warning(
                "%s channel %s for guild %s is not a text channel",
                feature,
                channel_id,
                guild.id,
            )
            return None
        return channel

    async def assign_auto_role(
        self, member: disnake.Member, role_id: int
    ) -> None:
        role = member.guild.get_role(role_id)
        if role is None:
            logging.warning(
                "Configured auto-role %s no longer exists in guild %s",
                role_id,
                member.guild.id,
            )
            return

        allowed, reason = self.can_assign_role(member.guild, role)
        if not allowed:
            logging.warning(
                "Could not assign auto-role %s in guild %s: %s",
                role_id,
                member.guild.id,
                reason,
            )
            return

        try:
            await member.add_roles(role, reason="Configured NomCarver auto-role")
            logging.info(
                "Assigned auto-role %s to member %s in guild %s",
                role.id,
                member.id,
                member.guild.id,
            )
        except disnake.HTTPException as exc:
            logging.warning(
                "Could not assign auto-role %s to member %s in guild %s: %s",
                role.id,
                member.id,
                member.guild.id,
                exc,
            )

    @commands.Cog.listener()
    async def on_member_join(self, member: disnake.Member) -> None:
        if member.bot:
            return

        try:
            async with async_session() as session:
                db = DB(session)
                settings = await db.get_welcome_settings(member.guild.id)
                member_settings = await db.get_guild_member_settings(member.guild.id)

            if member_settings and member_settings.auto_role_id:
                await self.assign_auto_role(member, member_settings.auto_role_id)

            if not settings or not settings.enabled:
                return

            channel = await self.get_text_channel(
                member.guild, settings.channel_id, feature="welcome"
            )
            if channel is None:
                return

            message = self.render_welcome_message(settings.message, member)
            await channel.send(
                message,
                allowed_mentions=disnake.AllowedMentions(
                    everyone=False,
                    roles=False,
                    users=True,
                    replied_user=False,
                ),
            )
            logging.info(
                "Welcomed member %s in guild %s", member.id, member.guild.id
            )
        except disnake.HTTPException as exc:
            logging.warning(
                "Could not send welcome message for member %s in guild %s: %s",
                member.id,
                member.guild.id,
                exc,
            )
        except Exception:
            # Event errors are normally isolated by disnake, but logging here
            # gives enough context to diagnose a bad server configuration.
            logging.exception(
                "Unexpected welcome-message error for member %s in guild %s",
                member.id,
                member.guild.id,
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: disnake.Member) -> None:
        if member.bot:
            return

        try:
            async with async_session() as session:
                db = DB(session)
                settings = await db.get_guild_member_settings(member.guild.id)

            if (
                not settings
                or not settings.leave_messages_enabled
                or not settings.leave_channel_id
            ):
                return

            channel = await self.get_text_channel(
                member.guild, settings.leave_channel_id, feature="leave-message"
            )
            if channel is None:
                return

            await channel.send(
                f"**{disnake.utils.escape_markdown(member.display_name)}** "
                f"has left **{disnake.utils.escape_markdown(member.guild.name)}**."
            )
            logging.info(
                "Posted leave message for member %s in guild %s",
                member.id,
                member.guild.id,
            )
        except disnake.HTTPException as exc:
            logging.warning(
                "Could not send leave message for member %s in guild %s: %s",
                member.id,
                member.guild.id,
                exc,
            )
        except Exception:
            logging.exception(
                "Unexpected leave-message error for member %s in guild %s",
                member.id,
                member.guild.id,
            )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_set_welcome")
    async def set_welcome(
        self,
        ctx: ACI,
        channel: disnake.TextChannel,
        message: str = DEFAULT_WELCOME_MESSAGE,
    ) -> None:
        """
        Configure the welcome channel and message.

        Parameters
        ----------
        channel: The channel where welcome messages will be posted.
        message: Supports {user}, {username}, {server}, and {member_count}.
        """
        if len(message) > MAX_TEMPLATE_LENGTH:
            await ctx.quick_embed(
                f"Welcome messages must be {MAX_TEMPLATE_LENGTH} characters or fewer.",
                ephemeral=True,
            )
            return

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_welcome_settings(ctx.guild.id)
                if settings:
                    settings.channel_id = channel.id
                    settings.message = message
                    settings.enabled = True
                else:
                    await db.add(
                        WelcomeSettings(
                            guild_id=ctx.guild.id,
                            channel_id=channel.id,
                            message=message,
                            enabled=True,
                        )
                    )

        await ctx.quick_embed(
            (
                f"Welcome messages enabled in {channel.mention}.\n"
                f"Template: {message}"
            ),
            ephemeral=True,
        )

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_disable_welcome")
    async def disable_welcome(self, ctx: ACI) -> None:
        """Disable welcome messages for this server."""
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_welcome_settings(ctx.guild.id)
                if not settings or not settings.enabled:
                    await ctx.quick_embed(
                        "Welcome messages are already disabled.", ephemeral=True
                    )
                    return
                settings.enabled = False

        await ctx.quick_embed("Welcome messages disabled.", ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_set_auto_role")
    async def set_auto_role(
        self, ctx: ACI, role: disnake.Role = None
    ) -> None:
        """Set a role for new members, or omit it to disable auto-role."""
        if role is not None:
            allowed, reason = self.can_assign_role(ctx.guild, role)
            if not allowed:
                await ctx.quick_embed(reason, ephemeral=True)
                return

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_guild_member_settings(ctx.guild.id)
                if settings is None:
                    if role is None:
                        await ctx.quick_embed(
                            "Auto-role is already disabled.", ephemeral=True
                        )
                        return
                    await db.add(
                        GuildMemberSettings(
                            guild_id=ctx.guild.id, auto_role_id=role.id
                        )
                    )
                else:
                    settings.auto_role_id = role.id if role else None

        if role:
            response = f"New members will receive {role.mention}."
        else:
            response = "Auto-role is now disabled."
        await ctx.quick_embed(response, ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_toggle_leave_messages")
    async def toggle_leave_messages(
        self, ctx: ACI, channel: disnake.TextChannel
    ) -> None:
        """Toggle member-leave messages in a configured text channel."""
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                settings = await db.get_guild_member_settings(ctx.guild.id)
                if settings is None:
                    settings = GuildMemberSettings(
                        guild_id=ctx.guild.id,
                        leave_channel_id=channel.id,
                        leave_messages_enabled=True,
                    )
                    await db.add(settings)
                else:
                    settings.leave_channel_id = channel.id
                    settings.leave_messages_enabled = (
                        not settings.leave_messages_enabled
                    )
                enabled = settings.leave_messages_enabled

        if enabled:
            response = f"Member-leave messages enabled in {channel.mention}."
        else:
            response = "Member-leave messages disabled."
        await ctx.quick_embed(response, ephemeral=True)

    @commands.guild_only()
    @is_guild_staff()
    @commands.slash_command(name="nc_welcome_settings")
    async def welcome_settings(self, ctx: ACI) -> None:
        """Show the current welcome-message configuration."""
        async with async_session() as session:
            db = DB(session)
            settings = await db.get_welcome_settings(ctx.guild.id)
            member_settings = await db.get_guild_member_settings(ctx.guild.id)

        if not settings and not member_settings:
            await ctx.quick_embed(
                "Welcome, auto-role, and leave-message settings have not been configured.",
                ephemeral=True,
            )
            return

        if settings:
            channel = ctx.guild.get_channel(settings.channel_id)
            channel_name = channel.mention if channel else f"`{settings.channel_id}`"
            status = "enabled" if settings.enabled else "disabled"
            template = settings.message
        else:
            channel_name = "Not configured"
            status = "disabled"
            template = "Not configured"

        auto_role = None
        leave_status = "disabled"
        leave_channel = "Not configured"
        if member_settings:
            auto_role = member_settings.auto_role_id
            if member_settings.leave_channel_id:
                leave_channel_obj = ctx.guild.get_channel(
                    member_settings.leave_channel_id
                )
                leave_channel = (
                    leave_channel_obj.mention
                    if leave_channel_obj
                    else f"`{member_settings.leave_channel_id}`"
                )
            if member_settings.leave_messages_enabled:
                leave_status = "enabled"
        auto_role_name = (
            ctx.guild.get_role(auto_role).mention
            if auto_role and ctx.guild.get_role(auto_role)
            else "Not configured"
        )
        await ctx.quick_embed(
            (
                f"Status: **{status}**\n"
                f"Channel: {channel_name}\n"
                f"Template: {template}\n"
                f"Auto-role: {auto_role_name}\n"
                f"Leave messages: **{leave_status}** ({leave_channel})"
            ),
            ephemeral=True,
        )


def setup(bot):
    bot.add_cog(WelcomeCog(bot))
