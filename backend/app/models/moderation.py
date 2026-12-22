from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from ..core import Base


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
