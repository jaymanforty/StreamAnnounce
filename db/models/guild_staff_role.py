from sqlalchemy import BigInteger, Column

from db.config import Base


class GuildStaffRole(Base):
    __tablename__ = "guild_staff_roles"

    guild_id = Column(BigInteger, primary_key=True)
    role_id = Column(BigInteger, primary_key=True)
