from sqlalchemy import Column, Integer, Boolean


from db.config import Base
from sqlalchemy.ext.hybrid import hybrid_property

class TwitchSettings(Base):
    __tablename__="twitch_settings"

    id = Column(Integer, primary_key=True)
    announcement_channel = Column(Integer)
    loop_length = Column(Integer)
    delete_message_on_stream_end = Column(Boolean)

    def __init__(self,announcement_channel, loop_length, delete_message_on_stream_end):
        self.announcement_channel = announcement_channel
        self.loop_length = loop_length
        self.delete_message_on_stream_end = delete_message_on_stream_end