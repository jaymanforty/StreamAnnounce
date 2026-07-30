from sqlalchemy import BigInteger, Column, String

from db.config import Base


def normalize_category_name(category_name: str) -> str:
    """Normalize Twitch category names for case-insensitive exact matching."""
    return " ".join(category_name.split()).casefold()


class TwitchCategoryFilter(Base):
    __tablename__ = "twitch_category_filters"

    guild_id = Column(BigInteger, primary_key=True)
    category_key = Column(String(100), primary_key=True)
    category_name = Column(String(100), nullable=False)
