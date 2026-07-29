from disnake.ext import commands

from constants import STAFF_ROLE


def is_guild_staff():
    """Allow server managers everywhere plus the legacy configured staff role."""

    async def predicate(ctx) -> bool:
        if ctx.guild is None:
            return False
        if ctx.author.guild_permissions.manage_guild:
            return True
        return bool(
            STAFF_ROLE
            and any(role.id == STAFF_ROLE for role in getattr(ctx.author, "roles", []))
        )

    return commands.check(predicate)
