from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String

from ..core import Base


class BooruGrant(Base):
    """An invite to look at a whole library from another server, and what became of it.

    Of the code in the link and of the token it is exchanged for only the hashes are kept.
    """

    __tablename__ = "booru_grants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # An admin gave it for the server library; see PublishedBooru.for_server_library.
    for_server_library = Column(Boolean, nullable=False, default=False)
    label = Column(String(100), nullable=False, default="")
    code_hash = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)  # of the invite, not of what it gave; null for never
    redeemed_at = Column(DateTime, nullable=True)
    token_hash = Column(String(64), nullable=True, unique=True)
    last_used_at = Column(DateTime, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            **{
                name: at.isoformat() if at else None
                for name, at in (
                    ("createdAt", self.created_at), ("expiresAt", self.expires_at),
                    ("redeemedAt", self.redeemed_at), ("lastUsedAt", self.last_used_at),
                )
            },
        }
