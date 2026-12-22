from sqlalchemy import Boolean, Column, ForeignKey, Integer

from ..core import Base


class ServerLibraryChoice(Base):
    """Which account's library everybody on this server sees. One row, made when an admin first chooses."""

    __tablename__ = "server_library"

    id = Column(Integer, primary_key=True)  # always 1
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    # What accounts add goes there, whether they ask for it or not. Admins still choose.
    everyone_shares = Column(Boolean, nullable=False, default=False)
    # EXIF and the like, such as where a photo was taken, is taken out of files added to it.
    remove_metadata = Column(Boolean, nullable=False, default=True)
