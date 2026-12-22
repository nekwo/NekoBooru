from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String

from ..core import Base


class AdminAction(Base):
    """Something an admin did. Rows are only ever added."""

    __tablename__ = "admin_actions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # The name is kept beside the id, so that an entry outlives the account.
    admin_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    admin_name = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False)
    about = Column(String(255), nullable=False, default="")
    at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "admin": self.admin_name,
            "action": self.action,
            "about": self.about,
            "at": self.at.isoformat(),
        }
