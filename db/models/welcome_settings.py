from sqlalchemy import BigInteger, Boolean, Column, String

from db.config import Base


class WelcomeSettings(Base):
    __tablename__ = "welcome_settings"

    guild_id = Column(BigInteger, primary_key=True)
    channel_id = Column(BigInteger, nullable=False)
    message = Column(String(1800), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
