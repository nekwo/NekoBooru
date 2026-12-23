from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text

from ..core import Base


class PublishedBooru(Base):
    """The part of one library that anybody may look at, without an account."""

    __tablename__ = "published_boorus"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    # An admin published it as the server library. A library that becomes the server library, or
    # stops being it, is somebody else's to publish: what was chosen before does not hold for it.
    for_server_library = Column(Boolean, nullable=False, default=False)
    name = Column(String(40), nullable=False, unique=True)  # its address: /b/<name>
    title = Column(String(100), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    contact = Column(String(300), nullable=False, default="")
    enabled = Column(Boolean, nullable=False, default=False)

    # What is let out: posts with one of these ratings and every required tag, but no excluded one.
    ratings = Column(JSON, nullable=False, default=list)
    required_tags = Column(JSON, nullable=False, default=list)  # names
    # [tag id, when it was made, name], the first two null for a tag not in use yet: one that is
    # renamed or merged later still keeps its posts in, and another that gets its id is not it.
    excluded_tags = Column(JSON, nullable=False, default=list)
    # Without this, no required tag means no posts, never all of them.
    everything = Column(Boolean, nullable=False, default=False)

    # Leave in the files what they say about themselves, such as where a photo was taken.
    keep_metadata = Column(Boolean, nullable=False, default=False)
    show_sources = Column(Boolean, nullable=False, default=False)
    listed = Column(Boolean, nullable=False, default=False)  # among the boorus of this server
    show_added = Column(Boolean, nullable=False, default=False)  # tells which boorus its owner added
    search_engines = Column(Boolean, nullable=False, default=False)  # may have it
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
