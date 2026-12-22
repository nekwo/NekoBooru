from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String

from ..core import Base


class SignUpCode(Base):
    """What an admin gives people so that they can make an account. Only its hash is kept."""

    __tablename__ = "sign_up_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    label = Column(String(100), nullable=False, default="")
    code_hash = Column(String(64), unique=True, nullable=False)
    # NULL: without limit.
    uses_left = Column(Integer, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "usesLeft": self.uses_left,
            "expiresAt": self.expires_at.isoformat() if self.expires_at else None,
            "createdAt": self.created_at.isoformat(),
        }
