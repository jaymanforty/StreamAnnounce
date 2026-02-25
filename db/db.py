from typing import List

from sqlalchemy.orm import Session
from sqlalchemy.future import select
from sqlalchemy import or_
from sqlalchemy.sql import func

from db.models.twitch_user import TwitchUser
from db.models.twitch_announce_settings import TwitchSettings
from db.models.owners import BotOwner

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

    async def get_twitch_user(self, user_id: int = None, username: str = None) -> TwitchUser:
        """ Get the twitch user object """

        q = select(TwitchUser).where(func.lower(TwitchUser.username) == func.lower(username))
        tw = await self.db_session.execute(q)
        tw = tw.scalars().first()
        return tw
    
    async def get_twitch_users(self) -> List[TwitchUser]:
        """ Get all twitch users in db """
        q = select(TwitchUser)
        tw = await self.db_session.execute(q)
        tw = tw.scalars().all()
        return tw
    
    async def get_twitch_settings(self) -> TwitchSettings:
        """ Get twitch settings object """
        q = select(TwitchSettings)
        tw = await self.db_session.execute(q)
        tw = tw.scalars().first()
        return tw