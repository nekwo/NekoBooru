from sqlalchemy import Column, DateTime, String

from ..core import Base


class FileToRemove(Base):
    """A stored file that goes once ``at`` has passed, unless a post has it then."""

    __tablename__ = "files_to_remove"

    sha256 = Column(String(64), primary_key=True)
    extension = Column(String(10), primary_key=True)
    at = Column(DateTime, nullable=False)
