from sqlalchemy import BigInteger, Boolean, Column

from db.config import Base


class GuildMemberSettings(Base):
    """Guild-specific settings for member join and leave events."""

    __tablename__ = "guild_member_settings"

    guild_id = Column(BigInteger, primary_key=True)
    auto_role_id = Column(BigInteger)
    leave_channel_id = Column(BigInteger)
    leave_messages_enabled = Column(Boolean, nullable=False, default=False)
