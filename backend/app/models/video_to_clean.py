from sqlalchemy import Column, ForeignKey, Integer

from ..core import Base


class VideoToClean(Base):
    """A post whose video may still say more than it should: an older version took only part of that out."""

    __tablename__ = "videos_to_clean"

    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True)
