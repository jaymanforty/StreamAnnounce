import os
from typing import List

from disnake.ext import commands

from db import async_session, DB
from extensions import ACI
from errors import CustomCommandError

async def list_of_cogs(ctx: ACI, user_input: str) -> List[str]:
    """ List of cogs for autocomp """
    filenames = os.listdir("cogs/")
    return [f[:-3] for f in filenames if f.endswith('.py') and user_input in f]


class OwnerCog(commands.Cog):

    def __init__(self, bot: commands.InteractionBot) -> None:
        self.bot = bot


    ############
    ### Cogs ###
    ############

    # /nc_reload_extension
    @commands.is_owner()
    @commands.slash_command(name="nc_reload_extension")
    async def reload_extension(
            self,
            ctx: ACI,
            cog_name: str = commands.Param(autocomplete=list_of_cogs)):
        """
        Reload a cog

        Parameters
        ----------
        cog_name: :class:`str`
            The name of the cog to reload
        """
        
        async with async_session() as session:
            db = DB(session)
            await db.check_owner(ctx.author.id)

            self.bot.reload_extension(f"cogs.{cog_name}")

        await ctx.quick_embed(f"Reloaded **{cog_name}**")

    # /nc_unload_extension
    @commands.is_owner()
    @commands.slash_command(name="nc_unload_extension")
    async def unload_extension(
        self, 
        ctx: ACI,
        cog_name: str = commands.Param(autocomplete=list_of_cogs)):
        """
        Unload a Cog

        Parameters
        ----------
        cog_name: :class:`str`
            The name of the cog to unload
        """
        async with async_session() as session:
            db = DB(session)
            await db.check_owner(ctx.author.id)

            self.bot.unload_extension(f"cogs.{cog_name}")

        await ctx.quick_embed(f"Unloaded cog **{cog_name}**")


    # /nc_load_extension
    @commands.is_owner()
    @commands.slash_command(name="nc_load_extension")
    async def load_extension(
        self, 
        ctx: ACI,
        cog_name: str = commands.Param(autocomplete=list_of_cogs)):
        """
        Unload a Cog

        Parameters
        ----------
        cog_name: :class:`str`
            The name of the cog to load
        """
        async with async_session() as session:
            db = DB(session)
            await db.check_owner(ctx.author.id)

            self.bot.load_extension(f"cogs.{cog_name}")

        await ctx.quick_embed(f"Loaded cog **{cog_name}**")


def setup(bot):
    bot.add_cog(OwnerCog(bot))
