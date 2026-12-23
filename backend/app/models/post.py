from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey, Index, Table, inspect
from sqlalchemy.orm import relationship

from ..core import Base

SAFETY_LEVELS = ("safe", "sketchy", "unsafe")
# What the ``hide`` parameter of a search may be: some of them with a comma between, or nothing.
HIDE_PATTERN = "^(({0})(,({0}))*)?$".format("|".join(SAFETY_LEVELS))


def _tag_detail(tag) -> dict:
    """Serialize a tag with its category, tolerating an unloaded relationship.

    Post queries eager-load Tag.category, but touching it when a caller forgot
    would raise MissingGreenlet under async rather than just losing a colour.
    """
    category = None
    if "category" not in inspect(tag).unloaded:
        category = tag.category
    return tag_detail_dict(
        tag.name,
        tag.display_name,
        tag.sankaku_name,
        tag.e621_name,
        tag.usage_count,
        category.name if category else None,
        category.color if category else None,
    )


def tag_detail_dict(
    name: str,
    display_name: str | None,
    sankaku_name: str | None,
    e621_name: str | None,
    usage_count: int | None,
    category_name: str | None = None,
    category_color: str | None = None,
) -> dict:
    """The tagDetails entry, from plain column values (see _tag_detail)."""
    return {
        "name": name,
        # Source spelling when the tagger supplied one ("miyu (blue archive)"),
        # otherwise the flattened name made readable.
        "displayName": display_name or name.replace("_", " "),
        "sankakuName": sankaku_name,
        "e621Name": e621_name,
        "category": category_name if category_name is not None else "general",
        "categoryColor": category_color if category_name is not None else "#808080",
        "usageCount": usage_count or 0,
    }


# Junction table for posts and tags
PostTag = Table(
    "post_tags",
    Base.metadata,
    Column("post_id", Integer, ForeignKey("posts.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Post(Base):
    __tablename__ = "posts"
    # A library has a file once; other libraries may have a post of the same file, which is
    # stored once for all of them. The hash comes first, so this also finds a file's posts.
    __table_args__ = (Index("ix_posts_file_owner", "sha256", "owner_id", unique=True),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    # Nullable only for rows created before the multi-user migration ran;
    # the bootstrap-admin flow backfills every such row to the first admin.
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    # Whose storage it counts for, and who may change it in the server library. Null, for posts
    # from before this and once that account is deleted, is the owner.
    added_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    sha256 = Column(String(64), nullable=False)
    # The hash of the file as it was sent, when its metadata was taken out before it was stored.
    original_sha256 = Column(String(64), nullable=True, index=True)
    # And its MD5, by which a booru knows it; null as well for files from before this was kept.
    original_md5 = Column(String(32), nullable=True, index=True)
    filename = Column(String(255), nullable=False)
    # What the file was called when it was uploaded. Names tell things about people, so only who may
    # change the post is told; null when nobody said.
    original_name = Column(String(255), nullable=True)
    extension = Column(String(10), nullable=False)
    file_size = Column(Integer, nullable=False)
    width = Column(Integer)
    height = Column(Integer)
    duration = Column(Float)  # For videos, in seconds
    safety = Column(String(10), default="safe")  # one of SAFETY_LEVELS
    source = Column(Text)
    # 64-bit perceptual hash (dHash) as 16-char hex, for near-duplicate
    # detection and "find similar". Null = not yet computed; "" = unhashable.
    phash = Column(String(16), nullable=True, index=True)
    # MD5 of the stored file, the id every booru publishes for its originals,
    # so a search result on one booru is matched to a copy imported from
    # another. Null = not yet computed; "" = file unreadable.
    md5 = Column(String(32), nullable=True, index=True)
    # How often the thumbnail was made again (see stored_files.replace_thumbnail). Null = never.
    thumb_version = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    # Soft-delete marker so deletions can propagate through sync (tombstone).
    deleted_at = Column(DateTime, nullable=True, index=True)
    # Who deleted it: restoring it in the server library is not for everyone (Rights.restorable). Null, for
    # posts deleted before this was kept and once that account is deleted, is the owner.
    deleted_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    # When a deleted post lost its file for good (library/deleted_posts.py). It is only a mark then.
    file_removed_at = Column(DateTime, nullable=True)

    # Relationships
    tags = relationship("Tag", secondary=PostTag, back_populates="posts")
    notes = relationship("Note", back_populates="post", cascade="all, delete-orphan")
    comments = relationship("Comment", back_populates="post", cascade="all, delete-orphan")
    pools = relationship("PoolPost", back_populates="post", cascade="all, delete-orphan")
    # One row per user who has favorited this post - each user favorites
    # independently, so this is a list even though most posts have 0 or 1.
    favorites = relationship("Favorite", back_populates="post", cascade="all, delete-orphan")
    ai_analyses = relationship("PostAiAnalysis", back_populates="post", cascade="all, delete-orphan")

    @property
    def content_path(self):
        """Path to the original file."""
        # extension already includes the dot (e.g., ".jpg")
        return f"{self.sha256[:2]}/{self.sha256}{self.extension}"

    @property
    def thumb_path(self):
        """Path to the thumbnail."""
        return f"{self.sha256[:2]}/{self.sha256}.jpg"

    @property
    def thumb_url(self):
        """The thumbnail's address, a new one each time it is made again: browsers never ask twice."""
        version = f"?v={self.thumb_version}" if self.thumb_version else ""
        return f"/api/media/thumbs/{self.thumb_path}{version}"

    def to_dict(
        self,
        current_user_id: int | None = None,
        *,
        tag_details: list[dict] | None = None,
        is_favorited: bool | None = None,
        shared_by: str | None = None,
        can_edit: bool = True,
        in_server_library: bool = False,
        added_by: str | None = None,
    ):
        """``shared_by`` names the owner when the post is not the reader's own, ``added_by`` whoever
        added it to somebody else's library."""
        # Callers that already fetched tags/favorites as plain rows (the list
        # endpoint) pass them in, so self.tags / self.favorites are never
        # touched - they are not loaded there and would raise under async.
        if tag_details is None:
            # Category/colour/count for the grouped tag sidebar. Post queries
            # eager-load Tag.category for this; _tag_detail() degrades to an
            # uncategorised entry rather than raising if some caller forgets,
            # because lazy-loading here would fail under async.
            tag_details = [_tag_detail(tag) for tag in self.tags] if self.tags else []
        if is_favorited is None:
            is_favorited = current_user_id is not None and any(
                f.user_id == current_user_id for f in (self.favorites or [])
            )
        return {
            "id": self.id,
            "sha256": self.sha256,
            "md5": self.md5,  # for the phone's offline search; null and "" as in the column
            "filename": self.filename,
            "originalName": self.original_name if can_edit else None,
            "extension": self.extension,
            "fileSize": self.file_size,
            "width": self.width,
            "height": self.height,
            "duration": self.duration,
            "safety": self.safety,
            "source": self.source,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
            "deletedAt": self.deleted_at.isoformat() if self.deleted_at else None,
            "tags": [detail["name"] for detail in tag_details],
            "tagDetails": tag_details,
            "isFavorited": is_favorited,
            "sharedBy": shared_by,
            "canEdit": can_edit,
            "inServerLibrary": in_server_library,
            "addedBy": added_by,
            "contentUrl": f"/api/media/posts/{self.content_path}",
            "thumbUrl": self.thumb_url,
        }
