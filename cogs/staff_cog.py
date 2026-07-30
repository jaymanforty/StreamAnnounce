import logging

import disnake
from disnake.ext import commands

from db import DB, GuildStaffRole, async_session
from extensions import ACI


class StaffCog(commands.Cog):
    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot

    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.slash_command(name="nc_add_staff_role")
    async def add_staff_role(self, ctx: ACI, role: disnake.Role) -> None:
        """Allow a role to configure this guild's bot features."""
        if role.is_default():
            await ctx.quick_embed(
                "The `@everyone` role cannot be configured as staff.",
                ephemeral=True,
            )
            return

        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                existing = await db.get_staff_role(ctx.guild.id, role.id)
                if existing:
                    await ctx.quick_embed(
                        f"{role.mention} is already a bot staff role.",
                        ephemeral=True,
                    )
                    return
                await db.add(
                    GuildStaffRole(guild_id=ctx.guild.id, role_id=role.id)
                )

        await ctx.quick_embed(
            f"{role.mention} can now configure this server's bot features.",
            ephemeral=True,
        )

    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.slash_command(name="nc_remove_staff_role")
    async def remove_staff_role(self, ctx: ACI, role: disnake.Role) -> None:
        """Remove a role from this guild's bot staff list."""
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                configured_role = await db.get_staff_role(ctx.guild.id, role.id)
                if not configured_role:
                    await ctx.quick_embed(
                        f"{role.mention} is not a bot staff role.",
                        ephemeral=True,
                    )
                    return
                await db.delete(configured_role)

        await ctx.quick_embed(
            f"{role.mention} can no longer configure this server's bot features.",
            ephemeral=True,
        )

    @commands.guild_only()
    @commands.has_guild_permissions(manage_guild=True)
    @commands.slash_command(name="nc_staff_roles")
    async def staff_roles(self, ctx: ACI) -> None:
        """List this guild's configured bot staff roles."""
        async with async_session() as session:
            db = DB(session)
            configured_roles = await db.get_staff_roles(ctx.guild.id)

        if not configured_roles:
            await ctx.quick_embed(
                (
                    "No bot staff roles are configured. Members with "
                    "**Manage Server** can still configure the bot."
                ),
                ephemeral=True,
            )
            return

        role_lines = []
        for configured_role in configured_roles:
            role = ctx.guild.get_role(configured_role.role_id)
            if role:
                role_lines.append(f"- {role.mention}")
            else:
                role_lines.append(f"- Deleted role (`{configured_role.role_id}`)")

        await ctx.quick_embed(
            "**Bot staff roles:**\n" + "\n".join(role_lines),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: disnake.Role) -> None:
        """Remove stale staff-role records when a Discord role is deleted."""
        async with async_session() as session:
            async with session.begin():
                db = DB(session)
                configured_role = await db.get_staff_role(role.guild.id, role.id)
                if configured_role:
                    await db.delete(configured_role)
                    logging.info(
                        "Removed deleted staff role %s from guild %s",
                        role.id,
                        role.guild.id,
                    )


def setup(bot):
    bot.add_cog(StaffCog(bot))
