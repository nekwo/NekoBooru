from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from ..core import Base


class SavedBooru(Base):
    """A booru on another server that an account added to its own."""

    __tablename__ = "saved_boorus"
    __table_args__ = (
        UniqueConstraint("owner_id", "address", "token", name="uq_saved_boorus_owner_address"),
        # An id is never given twice: browsers and imports know the booru as nb<id>.
        {"sqlite_autoincrement": True},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False, default="nekobooru")
    origin = Column(String(300), nullable=False)  # https://example.org
    name = Column(String(40), nullable=False, default="")  # empty for a library opened by an invite
    address = Column(String(400), nullable=False)
    title = Column(String(100), nullable=False, default="")
    adult = Column(Boolean, nullable=False, default=False)
    # What the invite gave, or empty. Needed as it is to ask with, so it must never be in an answer or a log.
    token = Column(String(200), nullable=False, default="")
    # Its server's key when it was added: who signs with it may say where the booru has moved to. Null: not known.
    public_key = Column(String(64), nullable=True)
    position = Column(Integer, nullable=False, default=0)
    added_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    state = Column(String(20), nullable=False, default="ok")  # ok, unreachable or gone, when it was last asked

    def to_dict(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "source": f"nb{self.id}",
            "address": self.address,
            "host": self.origin.partition("://")[2],
            "name": self.name,
            "title": self.title,
            "adult": self.adult,
            "private": bool(self.token),
            "order": self.position,
            "addedAt": self.added_at.isoformat(),
            "state": self.state,
        }


class HiddenBooru(Base):
    """A booru that is not to be suggested to an account, or by an admin's word to nobody here."""

    __tablename__ = "hidden_boorus"
    __table_args__ = (UniqueConstraint("owner_id", "address", name="uq_hidden_boorus_owner_address"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)  # null: for everybody
    address = Column(String(400), nullable=False)
