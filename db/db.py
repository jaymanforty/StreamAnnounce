from sqlalchemy.future import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import func

from db.models.twitch_user import TwitchUser
from db.models.twitch_announce_settings import TwitchSettings
from db.models.owners import BotOwner
from db.models.welcome_settings import WelcomeSettings
from db.models.guild_staff_role import GuildStaffRole
from db.models.guild_member_settings import GuildMemberSettings
from db.models.twitch_category_filter import TwitchCategoryFilter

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

    ### Twitch category filters ###

    async def get_twitch_category_filter(
        self, guild_id: int, category_key: str
    ) -> TwitchCategoryFilter:
        """Get one allowed Twitch category for one guild."""
        query = select(TwitchCategoryFilter).where(
            TwitchCategoryFilter.guild_id == guild_id,
            TwitchCategoryFilter.category_key == category_key,
        )
        result = await self.db_session.execute(query)
        return result.scalars().first()

    async def get_twitch_category_filters(
        self, guild_id: int
    ) -> list[TwitchCategoryFilter]:
        """Get a guild's allowed Twitch categories."""
        query = (
            select(TwitchCategoryFilter)
            .where(TwitchCategoryFilter.guild_id == guild_id)
            .order_by(func.lower(TwitchCategoryFilter.category_name))
        )
        result = await self.db_session.execute(query)
        return list(result.scalars().all())

    async def get_all_twitch_category_filters(
        self,
    ) -> list[TwitchCategoryFilter]:
        """Get all category filters for the polling pass."""
        query = select(TwitchCategoryFilter)
        result = await self.db_session.execute(query)
        return list(result.scalars().all())

    ### Guild staff roles ###

    async def get_staff_role(
        self, guild_id: int, role_id: int
    ) -> GuildStaffRole:
        """Get one configured staff role from one guild."""
        query = select(GuildStaffRole).where(
            GuildStaffRole.guild_id == guild_id,
            GuildStaffRole.role_id == role_id,
        )
        result = await self.db_session.execute(query)
        return result.scalars().first()

    async def get_staff_roles(self, guild_id: int) -> list[GuildStaffRole]:
        """Get all configured staff roles for one guild."""
        query = (
            select(GuildStaffRole)
            .where(GuildStaffRole.guild_id == guild_id)
            .order_by(GuildStaffRole.role_id)
        )
        result = await self.db_session.execute(query)
        return list(result.scalars().all())

    async def has_staff_role(self, guild_id: int, role_ids: list[int]) -> bool:
        """Return whether any supplied role is configured as staff in this guild."""
        if not role_ids:
            return False
        query = select(GuildStaffRole.role_id).where(
            GuildStaffRole.guild_id == guild_id,
            GuildStaffRole.role_id.in_(role_ids),
        )
        result = await self.db_session.execute(query)
        return result.first() is not None

    ### Welcome messages ###

    async def get_welcome_settings(self, guild_id: int) -> WelcomeSettings:
        """Get welcome-message settings for one Discord server."""
        q = select(WelcomeSettings).where(WelcomeSettings.guild_id == guild_id)
        result = await self.db_session.execute(q)
        return result.scalars().first()

    ### Member event settings ###

    async def get_guild_member_settings(
        self, guild_id: int
    ) -> GuildMemberSettings:
        """Get join/leave settings for one Discord server."""
        query = select(GuildMemberSettings).where(
            GuildMemberSettings.guild_id == guild_id
        )
        result = await self.db_session.execute(query)
        return result.scalars().first()
