from sqlalchemy import Column, Integer, Enum


from db.config import Base
from sqlalchemy.ext.hybrid import hybrid_property

class BotOwner(Base):
    __tablename__="owners"
    
    user_id = Column(Integer, primary_key=True)
    