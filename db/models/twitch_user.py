from sqlalchemy import BigInteger, Boolean, Column, Integer, String, UniqueConstraint

from db.config import Base
from sqlalchemy.ext.hybrid import hybrid_property

class TwitchUser(Base):
    __tablename__ = "twitch_users"
    __table_args__ = (
        UniqueConstraint("guild_id", "username", name="uq_twitch_user_guild_username"),
    )
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(BigInteger, nullable=False, index=True)
    username = Column(String, nullable=False)
    display_name = Column(String)
    twitch_user_id = Column(BigInteger, nullable=False)
    announce = Column(Boolean, default=True)
    announce_msg = Column(String)
    profile_pic = Column(String)

    @hybrid_property
    def display_announce_msg(self):
        return self.announce_msg or f"{self.username} has gone live on Twitch!"

    @hybrid_property
    def stream_display_name(self):
        return self.display_name or self.username
