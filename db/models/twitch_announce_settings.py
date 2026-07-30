from sqlalchemy import BigInteger, Boolean, Column, Integer

from db.config import Base

class TwitchSettings(Base):
    __tablename__ = "twitch_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(BigInteger, nullable=False, unique=True, index=True)
    announcement_channel = Column(BigInteger, nullable=False)
    loop_length = Column(Integer, nullable=False, default=1)
    delete_message_on_stream_end = Column(Boolean, nullable=False, default=True)
    stream_list_enabled = Column(Boolean, nullable=False, default=False)
    stream_list_message_id = Column(BigInteger)
