import uuid as uuid_lib
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship

from ..core import Base


def _new_uuid() -> str:
    return str(uuid_lib.uuid4())


class Pool(Base):
    __tablename__ = "pools"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # Nullable only for rows created before the multi-user migration ran;
    # the bootstrap-admin flow backfills every such row to the first admin.
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    # Stable cross-device identity for sync (server id is local-only).
    uuid = Column(String(36), unique=True, nullable=False, index=True, default=_new_uuid)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    posts = relationship("PoolPost", back_populates="pool", cascade="all, delete-orphan", order_by="PoolPost.order")

    def to_dict(
        self, post_count: int, *, shared_by: str | None = None, can_edit: bool = True, in_server_library: bool = False
    ):
        """As in Post.to_dict()."""
        return {
            "id": self.id,
            "uuid": self.uuid,
            "name": self.name,
            "description": self.description,
            "postCount": post_count,
            "sharedBy": shared_by,
            "canEdit": can_edit,
            "inServerLibrary": in_server_library,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
        }


class PoolPost(Base):
    __tablename__ = "pool_posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pool_id = Column(Integer, ForeignKey("pools.id", ondelete="CASCADE"), nullable=False)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    order = Column(Integer, default=0)

    pool = relationship("Pool", back_populates="posts")
    post = relationship("Post", back_populates="pools")
