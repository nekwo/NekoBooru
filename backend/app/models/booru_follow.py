from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from ..core import Base


class BooruFollow(Base):
    """A search on a saved booru whose new posts an account wants to hear of."""

    __tablename__ = "booru_follows"
    __table_args__ = (
        UniqueConstraint("owner_id", "booru_id", "q", name="uq_booru_follows_owner_search"),
        # An id is never given twice: a page that is still open names the search by it.
        {"sqlite_autoincrement": True},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    booru_id = Column(Integer, ForeignKey("saved_boorus.id", ondelete="CASCADE"), nullable=False, index=True)
    q = Column(String(1000), nullable=False, default="")
    checked_at = Column(DateTime, nullable=True)  # when it was last answered
    next_check_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    failures = Column(Integer, nullable=False, default=0)  # in a row
    problem = Column(String(300), nullable=True)
    # The newest post there was, by its date and id there; empty until the search was answered once.
    newest_date = Column(String(40), nullable=True)
    newest_id = Column(Integer, nullable=True)

    def to_dict(self, new_count: int):
        return {
            "id": self.id,
            "booruId": self.booru_id,
            "q": self.q,
            "newCount": new_count,
            "checkedAt": self.checked_at.isoformat() if self.checked_at else None,
            "problem": self.problem,
        }


class BooruNewPost(Base):
    """A post that came up in a followed search and was not seen yet: what its booru says of it, never its picture."""

    __tablename__ = "booru_new_posts"
    __table_args__ = (UniqueConstraint("follow_id", "post_id", name="uq_booru_new_posts_follow_post"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    follow_id = Column(Integer, ForeignKey("booru_follows.id", ondelete="CASCADE"), nullable=False)
    post_id = Column(Integer, nullable=False)
    post = Column(JSON, nullable=False)
