from sqlalchemy.future import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from db.models.twitch_user import TwitchUser
from db.models.twitch_announce_settings import TwitchSettings
from db.models.owners import BotOwner
from db.models.welcome_settings import WelcomeSettings

from errors import CustomCommandError

class DB:
    def __init__(self, session: Session) -> None:
        self.db_session = session

    ############
    ### UTIL ###
    ############
    async def add(self, obj):
        self.db_session.add(obj)
        await self.db_session.flush()
    
    async def delete(self, obj):
        await self.db_session.delete(obj)
        await self.db_session.flush()


    #############
    ### Owner ###
    #############
    async def check_owner(self, user_id: int) -> bool:
        """ Check if user_id is an owner of the bot """

        q = select(BotOwner).where(BotOwner.user_id == user_id)
        u = await self.db_session.execute(q)
        u = u.scalars().first()
        if not u: raise CustomCommandError("Only owners can run this command.")
        return True
    
    ### Twitch ###

    async def get_twitch_user(self, guild_id: int, username: str) -> TwitchUser:
        """Get one Twitch user belonging to one Discord guild."""
        query = select(TwitchUser).where(
            TwitchUser.guild_id == guild_id,
            func.lower(TwitchUser.username) == username.lower(),
        )
        result = await self.db_session.execute(query)
        return result.scalars().first()
    
    async def get_twitch_users(self, guild_id: int = None) -> list[TwitchUser]:
        """Get Twitch users for one guild, or all assigned users for polling."""
        query = select(TwitchUser).where(TwitchUser.guild_id.is_not(None))
        if guild_id is not None:
            query = query.where(TwitchUser.guild_id == guild_id)
        query = query.order_by(func.lower(TwitchUser.username))
        result = await self.db_session.execute(query)
        return list(result.scalars().all())
    
    async def get_twitch_settings(self, guild_id: int) -> TwitchSettings:
        """Get stream settings for one Discord guild."""
        query = select(TwitchSettings).where(TwitchSettings.guild_id == guild_id)
        result = await self.db_session.execute(query)
        return result.scalars().first()

    async def get_all_twitch_settings(self) -> list[TwitchSettings]:
        """Get settings for every configured Discord guild."""
        query = select(TwitchSettings).where(TwitchSettings.guild_id.is_not(None))
        result = await self.db_session.execute(query)
        return list(result.scalars().all())

    ### Welcome messages ###

    async def get_welcome_settings(self, guild_id: int) -> WelcomeSettings:
        """Get welcome-message settings for one Discord server."""
        q = select(WelcomeSettings).where(WelcomeSettings.guild_id == guild_id)
        result = await self.db_session.execute(q)
        return result.scalars().first()
