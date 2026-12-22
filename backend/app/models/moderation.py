from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from ..core import Base


class BlockedFile(Base):
    """A file nobody on this server can add any more."""

    __tablename__ = "blocked_files"

    sha256 = Column(String(64), primary_key=True)
    # The same file before its metadata was taken out, or null.
    original_sha256 = Column(String(64), nullable=True, index=True)
    reason = Column(Text, nullable=True)  # as it was reported, or null
    blocked_by = Column(String(64), nullable=False)  # the admin's name, which outlives the account
    at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {"sha256": self.sha256, "at": self.at.isoformat(), "blockedBy": self.blocked_by, "reason": self.reason}


class PostReport(Base):
    """Somebody telling the admins about a post another account shares with them."""

    __tablename__ = "post_reports"
    __table_args__ = (UniqueConstraint("post_id", "reported_by_id", name="uq_post_reports_post_person"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column(Integer, ForeignKey("posts.id", ondelete="CASCADE"), nullable=False)
    reported_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reason = Column(Text, nullable=False)
    at = Column(DateTime, nullable=False, default=datetime.utcnow)
    dismissed_at = Column(DateTime, nullable=True)
