from sqlalchemy import Column, Integer, Enum, String, Boolean

from db.config import Base
from sqlalchemy.ext.hybrid import hybrid_property

class TwitchUser(Base):
    __tablename__="twitch_users"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    username=Column(String)
    twitch_user_id=Column(Integer)
    announce=Column(Boolean, default=True)
    announce_msg = Column(String)
    profile_pic = Column(String)

    @hybrid_property
    def display_announce_msg(self):
        return self.announce_msg or f"{self.username} has gone live on Twitch!"