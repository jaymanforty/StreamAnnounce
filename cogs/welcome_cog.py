import logging

import disnake
from disnake.ext import commands

from checks import is_guild_staff
from db import DB, WelcomeSettings, async_session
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

    @commands.Cog.listener()
    async def on_member_join(self, member: disnake.Member) -> None:
        if member.bot:
            return

        try:
            async with async_session() as session:
                db = DB(session)
                settings = await db.get_welcome_settings(member.guild.id)

            if not settings or not settings.enabled:
                return

            channel = member.guild.get_channel(settings.channel_id)
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(settings.channel_id)
                except (
                    disnake.NotFound,
                    disnake.Forbidden,
                    disnake.HTTPException,
                ) as exc:
                    logging.warning(
                        "Could not fetch welcome channel %s for guild %s: %s",
                        settings.channel_id,
                        member.guild.id,
                        exc,
                    )
                    return

            if not isinstance(channel, disnake.TextChannel):
                logging.warning(
                    "Welcome channel %s for guild %s is not a text channel",
                    settings.channel_id,
                    member.guild.id,
                )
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
    @commands.slash_command(name="nc_welcome_settings")
    async def welcome_settings(self, ctx: ACI) -> None:
        """Show the current welcome-message configuration."""
        async with async_session() as session:
            db = DB(session)
            settings = await db.get_welcome_settings(ctx.guild.id)

        if not settings:
            await ctx.quick_embed(
                "Welcome messages have not been configured.", ephemeral=True
            )
            return

        channel = ctx.guild.get_channel(settings.channel_id)
        channel_name = channel.mention if channel else f"`{settings.channel_id}`"
        status = "enabled" if settings.enabled else "disabled"
        await ctx.quick_embed(
            (
                f"Status: **{status}**\n"
                f"Channel: {channel_name}\n"
                f"Template: {settings.message}"
            ),
            ephemeral=True,
        )


def setup(bot):
    bot.add_cog(WelcomeCog(bot))
