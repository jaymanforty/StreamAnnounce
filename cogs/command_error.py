import datetime
import logging

from disnake.ext import commands

from extensions import ACI
from errors import CustomCommandError

class CommandErrorCog(commands.Cog):
    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_slash_command_error(
        self,
        ctx: ACI,
        error) -> None:
        """
        Listener that handles all errors
        """

        if isinstance(error, commands.errors.CheckFailure):
            await ctx.quick_embed("You are not allowed to use this!", ephemeral=True)
        elif isinstance(error, CustomCommandError):
            await ctx.quick_embed(error.m, ephemeral=True)
        elif isinstance(error, commands.errors.CommandOnCooldown):
            hms = str(datetime.timedelta(seconds=round(error.retry_after)))
            hms = f"{hms.split(':')[0]}h:{hms.split(':')[1]}m:{hms.split(':')[2]}s"
            await ctx.quick_embed(f"You cannot use this command. Try again in **{hms}**.", ephemeral=True)                   
        else:
            await ctx.send(error)
            logging.error(f"Unhandled Exception from command: {ctx.application_command}", exc_info=error)


def setup(bot):
    bot.add_cog(CommandErrorCog(bot))