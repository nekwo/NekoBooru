from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String

from ..core import Base


class CdnClearing(Base):
    """Something the image CDN has yet to be told to drop."""

    __tablename__ = "cdn_clearings"

    id = Column(Integer, primary_key=True)
    tag = Column(String(64), nullable=False)  # a file's SHA-256, or the tag all of them have
    at = Column(DateTime, nullable=False, default=datetime.utcnow)
