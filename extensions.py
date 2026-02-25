from disnake import ApplicationCommandInteraction , Embed


###################
### quick_embed ###
###################
class ACI(ApplicationCommandInteraction):
    
    async def quick_embed(self, msg: str , ephemeral=False) -> None:
        """ Quickly build an embed for response to an interaction """
        e = Embed(description=msg)
        await self.send(embed=e, ephemeral=ephemeral)

    ApplicationCommandInteraction.quick_embed = quick_embed