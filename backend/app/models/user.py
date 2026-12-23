from datetime import datetime
from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint

from ..core import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    is_admin = Column(Boolean, nullable=False, default=False)
    # Locked out, the library untouched.
    is_active = Column(Boolean, nullable=False, default=True)
    # What the account may do (accounts/permissions.py); an admin sets them.
    can_browse_boorus = Column(Boolean, nullable=False, default=True, server_default="1")
    can_download_links = Column(Boolean, nullable=False, default=True, server_default="1")
    can_use_ai = Column(Boolean, nullable=False, default=True, server_default="1")
    can_add_to_server_library = Column(Boolean, nullable=False, default=False, server_default="0")
    # Bytes the files of the posts it added may take; NULL: as much as there is.
    storage_limit = Column(BigInteger, nullable=True)
    # Set once the account is being deleted; its row goes last (accounts/leaving.py).
    leaving_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "isAdmin": bool(self.is_admin),
            "isActive": bool(self.is_active),
            "createdAt": self.created_at.isoformat() if self.created_at else None,
        }


class Session(Base):
    """Server-side session backing the httpOnly login cookie.

    The cookie holds a random token and the id is its SHA-256, so a lookup is
    a direct primary-key hit and nobody signs in with what a backup holds.
    Storing it server-side (rather than a signed JWT) is what makes
    logout/deactivation/password-reset take effect instantly.
    """

    __tablename__ = "sessions"

    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)
    user_agent = Column(String(255), nullable=True)


class ApiToken(Base):
    """Long-lived bearer token for non-cookie clients (browser extension, sync).

    Only the SHA-256 hash is persisted; the raw token is shown to the user
    exactly once, at creation time, the same way ``NEKO_TAGGER_WORKER_TOKEN``
    is handled - it never round-trips back out of the database.
    """

    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(100), nullable=False, default="Extension")
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)

    def to_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "lastUsedAt": self.last_used_at.isoformat() if self.last_used_at else None,
        }


class LibraryShare(Base):
    """A read-only grant: ``owner_id`` lets ``grantee_id`` see their library.

    Owner-managed and off by default - sharing only exists once the owner
    creates a row here, never implicitly (e.g. admins get no free access).
    It is an offer that shows nothing until the grantee accepts it.
    """

    __tablename__ = "library_shares"
    __table_args__ = (UniqueConstraint("owner_id", "grantee_id", name="uq_library_shares_owner_grantee"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    grantee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    accepted = Column(Boolean, nullable=False, default=False, server_default="0")
    created_at = Column(DateTime, default=datetime.utcnow)


class DeclinedShare(Base):
    """``grantee_id`` does not want to see ``owner_id``'s library, whatever LibraryShare says.

    Apart from the share itself, so that the owner cannot undo it by sharing again.
    """

    __tablename__ = "declined_shares"

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    grantee_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
