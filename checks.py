from disnake.ext import commands

from db import DB, async_session


async def user_is_guild_staff(ctx) -> bool:
    """Allow guild managers or members with a guild-configured staff role."""
    if ctx.guild is None:
        return False
    if ctx.author.guild_permissions.manage_guild:
        return True

    role_ids = [role.id for role in getattr(ctx.author, "roles", [])]
    async with async_session() as session:
        db = DB(session)
        return await db.has_staff_role(ctx.guild.id, role_ids)


def is_guild_staff():
    return commands.check(user_is_guild_staff)
