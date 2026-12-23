from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from ..core import Base


class DirectoryEntry(Base):
    """A booru of another server that asked to be on this server's list, and what became of that."""

    __tablename__ = "directory_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    address = Column(String(400), nullable=False, unique=True)
    origin = Column(String(300), nullable=False, index=True)  # its server
    title = Column(String(100), nullable=False, default="")
    adult = Column(Boolean, nullable=False, default=False)
    note = Column(Text, nullable=False, default="")
    # What its server signed the application with, and whether that is another key than the one known for it.
    public_key = Column(String(64), nullable=False)
    key_changed = Column(Boolean, nullable=False, default=False)
    signed_at = Column(DateTime, nullable=False)  # as the application says: the same one is not taken twice
    state = Column(String(20), nullable=False, default="asked")  # asked, listed, refused, removed
    at = Column(DateTime, nullable=False, default=datetime.utcnow)
    decided_by = Column(String(64), nullable=True)  # the admin's name, which outlives the account
    # Whether a listed one is still there (boorus/listed.py). Deciding on it starts this afresh.
    problem = Column(String(20), nullable=True)  # closed, unreachable: while set, nobody is offered it
    failures = Column(Integer, nullable=False, default=0, server_default="0")  # looks in a row that found nothing
    checked_at = Column(DateTime, nullable=True)  # when it last answered
    next_check_at = Column(DateTime, nullable=True)  # None: at once
    # What it says of itself now, when that is not what an admin decided on.
    title_before = Column(String(100), nullable=True)  # while it has another
    adult_added = Column(Boolean, nullable=False, default=False, server_default="0")  # marked by a look, not by an admin
    says_adult = Column(Boolean, nullable=True)  # when it was last asked
    moved_from = Column(String(300), nullable=True)  # its server's old address

    def to_dict(self):
        return {
            "id": self.id,
            "address": self.address,
            "title": self.title,
            "adult": self.adult,
            "note": self.note,
            "state": self.state,
            "keyChanged": self.key_changed,
            "at": self.at.isoformat(),
            "decidedBy": self.decided_by,
            "problem": self.problem,
            "checkedAt": self.checked_at.isoformat() if self.checked_at else None,
            "titleBefore": self.title_before,
            "adultAdded": self.adult_added,
            "saysNotAdult": self.adult and self.says_adult is False,
            "movedFrom": self.moved_from,
        }
