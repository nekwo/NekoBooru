"""Bringing a database up to the current tables and columns."""
from __future__ import annotations

import hashlib
import uuid

from sqlalchemy.exc import DBAPIError

from ..core import Base, get_engine
from .ai_analysis import searchable_words
from .booru_follow import BooruFollow, BooruNewPost
from .data_repairs import ANALYSIS_WORDS_SPACED, USAGE_RECOUNTED, data_repair_done, mark_data_repair_done

# SQLite cannot alter a table's constraints, so these two are rebuilt from here.
CREATE_POST_TAGS = """
CREATE TABLE post_tags (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (post_id, tag_id)
)
"""
CREATE_TAG_IMPLICATIONS = """
CREATE TABLE tag_implications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    antecedent_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    consequent_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE
)
"""


async def create_schema() -> None:
    """Create missing tables, then migrate the ones an older version left."""
    async with get_engine().begin() as conn:
        # Python's sqlite3 only opens a transaction at the first INSERT or UPDATE, so without
        # this an upgrade that is cut off keeps the renamed tables and loses what was in them.
        await conn.exec_driver_sql("BEGIN IMMEDIATE")
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_migrate)


def _migrate(conn) -> None:
    """Lightweight, idempotent schema migrations for existing databases.

    ``create_all`` only creates missing *tables*, never new columns on existing
    ones, so a live database needs explicit ALTERs. The order matters where a
    comment says so.
    """
    # What an account may do; whoever was here before may do what they always could.
    for tick in ("can_browse_boorus", "can_download_links", "can_use_ai"):
        _add_column(conn, "users", tick, "BOOLEAN NOT NULL DEFAULT 1")
    _add_column(conn, "users", "can_add_to_server_library", "BOOLEAN NOT NULL DEFAULT 0")
    _add_column(conn, "users", "storage_limit", "BIGINT")
    _add_column(conn, "users", "leaving_at", "DATETIME")
    # Source spelling of a tag before normalize_tag() flattened it, so the UI
    # can show "miyu (blue archive)" for the stored "miyu_blue_archive".
    _add_column(conn, "tags", "display_name", "VARCHAR(255)")
    # Soft-delete marker on posts.
    _add_column(conn, "posts", "deleted_at", "DATETIME", index=True)
    # Perceptual hash for near-duplicate / similarity search.
    _add_column(conn, "posts", "phash", "VARCHAR(16)", index=True)
    # Booru-style file id; content_md5.backfill_md5s() fills existing rows.
    _add_column(conn, "posts", "md5", "VARCHAR(32)", index=True)
    # Part of the thumbnail's address, so browsers fetch one that was made again.
    _add_column(conn, "posts", "thumb_version", "INTEGER DEFAULT 0")
    _give_uuids(conn)
    _hash_session_ids(conn)
    _keep_present_shares(conn)

    # Multi-user: ownership columns. Nullable at the DB level - NULL means
    # "not yet claimed" and is only possible on a pre-existing install before
    # its first-admin bootstrap runs (see accounts/users.py), which backfills
    # every such row to the new admin in one transaction.
    for table in ("posts", "pools", "upload_jobs", "auto_tag_jobs"):
        _add_column(conn, table, "owner_id", "INTEGER REFERENCES users(id)", index=True)
    _allow_a_file_in_every_library(conn)
    _make_tags_private(conn)
    _repoint_stale_tag_references(conn)
    # sync_log: NULL user_id = a pre-bootstrap change from before any user
    # existed; non-NULL = scoped to that user's own library (every entity,
    # tags included, is per-user now).
    _add_column(conn, "sync_log", "user_id", "INTEGER REFERENCES users(id)", index=True)
    _assign_unowned_rows(conn)
    _make_favorites_per_user(conn)

    _add_column(conn, "posts", "added_by_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL", index=True)
    _add_column(conn, "posts", "deleted_by_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL", index=True)
    _add_column(conn, "posts", "original_sha256", "VARCHAR(64)", index=True)
    _add_column(conn, "posts", "original_md5", "VARCHAR(32)", index=True)
    _add_column(conn, "posts", "original_name", "VARCHAR(255)")
    _add_column(conn, "posts", "file_removed_at", "DATETIME")
    _add_column(conn, "upload_jobs", "library", "VARCHAR(10)")
    for table in ("comments", "notes"):
        _add_column(conn, table, "author_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL", index=True)

    # How Sankaku and e621 spell a tag they name differently. Added after
    # _make_tags_private(), which copies a fixed column list.
    _add_column(conn, "tags", "sankaku_name", "VARCHAR(255)")
    _add_column(conn, "tags", "e621_name", "VARCHAR(255)")
    _add_column(conn, "tag_aliases", "replaced_tag_id", "INTEGER", index=True)
    _add_column(conn, "tag_aliases", "replaced_tag_made", "VARCHAR(40)")
    _add_column(conn, "published_boorus", "show_added", "BOOLEAN NOT NULL DEFAULT 0")
    _give_follows_ids_of_their_own(conn)
    _add_column(conn, "directory_entries", "problem", "VARCHAR(20)")
    _add_column(conn, "directory_entries", "failures", "INTEGER NOT NULL DEFAULT 0")
    _add_column(conn, "directory_entries", "checked_at", "DATETIME")
    _add_column(conn, "directory_entries", "next_check_at", "DATETIME")
    _add_column(conn, "directory_entries", "title_before", "VARCHAR(100)")
    _add_column(conn, "directory_entries", "adult_added", "BOOLEAN NOT NULL DEFAULT 0")
    _add_column(conn, "directory_entries", "says_adult", "BOOLEAN")
    _add_column(conn, "directory_entries", "moved_from", "VARCHAR(300)")
    _add_column(conn, "saved_boorus", "public_key", "VARCHAR(64)")

    # post_tags' primary key is (post_id, tag_id), which cannot answer "which
    # posts carry tag X" - the lookup every tag search, negation and
    # neighbor query makes. Without this SQLite built a throwaway automatic
    # index over the whole junction table inside every such statement
    # (~0.5 s each at ~360k rows). Placed after the post_tags rebuilds above,
    # which recreate the table without it.
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_post_tags_tag_id ON post_tags(tag_id, post_id)"
    )
    # Listing, counting and sorting a library read only this index; the posts' own rows are
    # wide, and reading every one of them was most of a page's time. The first three
    # columns find and order the live posts of a library, the rest are what searches
    # filter and sort by.
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_posts_listing ON posts("
        "owner_id, deleted_at, created_at, id, safety, width, height, file_size, extension, phash)"
    )
    # And for the room each account's posts take, which every upload asks (accounts/storage.py).
    # The last column is there only so that the first can be read from the index as well.
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_posts_space ON posts("
        "coalesce(added_by_id, owner_id), deleted_at, owner_id, deleted_by_id, file_size, added_by_id)"
    )
    for replaced in ("ix_posts_storage", "ix_posts_room"):  # from when other posts counted
        conn.exec_driver_sql(f"DROP INDEX IF EXISTS {replaced}")
    # The same for finding tags by a part of their name, most used first.
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_tags_listing ON tags(owner_id, usage_count DESC, id, name, created_at)"
    )
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_pool_posts_pool_id ON pool_posts(pool_id, post_id)")
    # Deleting a tag looks for what names it. Without these that read both tables whole, for each
    # tag: minutes for a library of 30k tags, and seconds at a time in which nobody else could write.
    for table, column in (
        ("tag_aliases", "target_id"), ("tag_implications", "antecedent_id"), ("tag_implications", "consequent_id")
    ):
        conn.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table}({column})")
    _recount_tag_usage(conn)
    _index_ai_analysis(conn)


def _column_exists(conn, table: str, column: str) -> bool:
    rows = conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _add_column(conn, table: str, column: str, definition: str, *, index: bool = False) -> None:
    if _column_exists(conn, table, column):
        return
    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    if index:
        conn.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table}({column})")


def _allow_a_file_in_every_library(conn) -> None:
    """A file was one post's, whoever owned it; now it is unique per library."""
    conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_posts_file_owner ON posts(sha256, owner_id)")
    conn.exec_driver_sql("DROP INDEX IF EXISTS ix_posts_sha256")


def _give_uuids(conn) -> None:
    """Stable cross-device uuids on pools, notes and comments, existing rows included."""
    for table in ("pools", "notes", "comments"):
        if not _column_exists(conn, table, "uuid"):
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN uuid VARCHAR(36)")
        missing = conn.exec_driver_sql(
            f"SELECT id FROM {table} WHERE uuid IS NULL OR uuid = ''"
        ).fetchall()
        for (row_id,) in missing:
            conn.exec_driver_sql(
                f"UPDATE {table} SET uuid = '{uuid.uuid4()}' WHERE id = {row_id}"
            )
        conn.exec_driver_sql(
            f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{table}_uuid ON {table}(uuid)"
        )


def _hash_session_ids(conn) -> None:
    """Sessions were kept by what the cookie holds, 43 characters. A hash has 64."""
    for (session_id,) in conn.exec_driver_sql("SELECT id FROM sessions WHERE length(id) <> 64").fetchall():
        hashed = hashlib.sha256(session_id.encode()).hexdigest()
        conn.exec_driver_sql("UPDATE sessions SET id = ? WHERE id = ?", (hashed, session_id))


def _keep_present_shares(conn) -> None:
    """Shares from before they had to be accepted were seen at once, and stay so."""
    if not _column_exists(conn, "library_shares", "accepted"):
        _add_column(conn, "library_shares", "accepted", "BOOLEAN NOT NULL DEFAULT 0")
        conn.exec_driver_sql("UPDATE library_shares SET accepted = 1")


def _make_tags_private(conn) -> None:
    """Give tags, categories and aliases an owner, keeping every row and link."""
    # Multi-user: tags/categories/aliases become private per library (each
    # user's own vocabulary, shared only via LibraryShare) instead of one
    # instance-wide set. SQLite can't ALTER a UNIQUE constraint, so - like
    # _make_favorites_per_user() - swap the old single-column unique index
    # for a new UNIQUE(owner_id, name) one via a full table rebuild.
    #
    # tags.category_id -> tag_categories and tag_aliases.target_id -> tags
    # are live foreign keys, and SQLite silently rewrites a referencing
    # table's FK text to point at the new name whenever the table it
    # references is RENAMEd (e.g. tags -> tags_old repoints
    # tag_aliases.target_id at "tags_old"). Rebuilding one table at a time
    # (rename -> recreate -> drop the old one) then trips a FOREIGN KEY
    # constraint failure on that DROP, because some *other*, not-yet-rebuilt
    # table's schema now references the very "_old" table being dropped.
    # Rebuilding in three separate passes - rename everything first, then
    # recreate everything (parents before children, so a fresh CREATE's
    # REFERENCES clause always names an already-real table), then drop every
    # "_old" table last (children before parents, so nothing still
    # references what's being dropped) - avoids that entirely.
    #
    # post_tags.tag_id and tag_implications.antecedent_id/consequent_id are
    # NOT part of this trio but still reference tags(id) ON DELETE CASCADE,
    # so they get the exact same silent FK rewrite the moment "tags" is
    # renamed to "tags_old" - and SQLite honors ON DELETE CASCADE on a DROP
    # TABLE the same as on a DELETE, so the final "DROP TABLE tags_old"
    # below silently deleted every row of both tables (an earlier build of
    # this migration didn't rebuild them here and shipped that data loss).
    # They're rebuilt in the same three passes as the trio - renamed here,
    # recreated further down once "tags" exists again, dropped last - so by
    # the time tags_old is dropped nothing still cascade-references it.
    #
    # Gated on *any* of the three still missing owner_id, and all three are
    # always rebuilt together (never just the missing ones) so the FK chain
    # above stays intact. A table that already has owner_id (e.g. a dev
    # server's autoreloader restarted mid-migration last time, part-applying
    # it) keeps its existing values via the had_owner flags below rather
    # than being reset to NULL.
    had_tags_owner = _column_exists(conn, "tags", "owner_id")
    had_categories_owner = _column_exists(conn, "tag_categories", "owner_id")
    had_aliases_owner = _column_exists(conn, "tag_aliases", "owner_id")
    if had_tags_owner and had_categories_owner and had_aliases_owner:
        return
    # An interrupted earlier attempt (e.g. the dev server's autoreloader
    # killing the process mid-migration) could leave a "_old" table behind
    # in versions before create_schema() ran in one transaction.
    # Reverse dependency order (children before parents), same reasoning
    # as the real drop pass below: a leftover tag_aliases_old could
    # itself hold a live FK to a leftover tags_old.
    for table in ("tag_aliases", "post_tags", "tag_implications", "tags", "tag_categories"):
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table}_old")

    conn.exec_driver_sql("ALTER TABLE tag_categories RENAME TO tag_categories_old")
    conn.exec_driver_sql("ALTER TABLE tags RENAME TO tags_old")
    conn.exec_driver_sql("ALTER TABLE tag_aliases RENAME TO tag_aliases_old")
    conn.exec_driver_sql("ALTER TABLE post_tags RENAME TO post_tags_old")
    conn.exec_driver_sql("ALTER TABLE tag_implications RENAME TO tag_implications_old")

    conn.exec_driver_sql(
        """
        CREATE TABLE tag_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER REFERENCES users(id),
            name VARCHAR(50) NOT NULL,
            color VARCHAR(7),
            "order" INTEGER,
            UNIQUE(owner_id, name)
        )
        """
    )
    conn.exec_driver_sql(
        'INSERT INTO tag_categories (id, owner_id, name, color, "order") '
        f'SELECT id, {"owner_id" if had_categories_owner else "NULL"}, name, color, "order" '
        "FROM tag_categories_old"
    )

    conn.exec_driver_sql(
        """
        CREATE TABLE tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER REFERENCES users(id),
            name VARCHAR(255) NOT NULL,
            display_name VARCHAR(255),
            category_id INTEGER REFERENCES tag_categories(id),
            usage_count INTEGER,
            created_at DATETIME,
            UNIQUE(owner_id, name)
        )
        """
    )
    conn.exec_driver_sql(
        f"INSERT INTO tags (id, owner_id, name, display_name, category_id, usage_count, created_at) "
        f'SELECT id, {"owner_id" if had_tags_owner else "NULL"}, name, display_name, category_id, '
        "usage_count, created_at FROM tags_old"
    )

    conn.exec_driver_sql(
        """
        CREATE TABLE tag_aliases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER REFERENCES users(id),
            alias_name VARCHAR(255) NOT NULL,
            target_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
            UNIQUE(owner_id, alias_name)
        )
        """
    )
    conn.exec_driver_sql(
        "INSERT INTO tag_aliases (id, owner_id, alias_name, target_id) "
        f'SELECT id, {"owner_id" if had_aliases_owner else "NULL"}, alias_name, target_id '
        "FROM tag_aliases_old"
    )

    # "tags" (the new one, live again) exists by this point, so these
    # REFERENCES clauses bind to it directly rather than getting rewritten.
    conn.exec_driver_sql(CREATE_POST_TAGS)
    conn.exec_driver_sql(
        "INSERT INTO post_tags (post_id, tag_id) SELECT post_id, tag_id FROM post_tags_old"
    )

    conn.exec_driver_sql(CREATE_TAG_IMPLICATIONS)
    conn.exec_driver_sql(
        "INSERT INTO tag_implications (id, antecedent_id, consequent_id) "
        "SELECT id, antecedent_id, consequent_id FROM tag_implications_old"
    )

    # Children before parents: post_tags_old/tag_implications_old/
    # tag_aliases_old all still carry a live ON DELETE CASCADE reference
    # to tags_old, so they must be dropped before tags_old is - dropping
    # tags_old first would cascade-delete the very rows just copied out
    # of them (this is exactly the data loss described above).
    conn.exec_driver_sql("DROP TABLE tag_aliases_old")
    conn.exec_driver_sql("DROP TABLE post_tags_old")
    conn.exec_driver_sql("DROP TABLE tag_implications_old")
    conn.exec_driver_sql("DROP TABLE tags_old")
    conn.exec_driver_sql("DROP TABLE tag_categories_old")

    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_tag_categories_owner_id ON tag_categories(owner_id)"
    )
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_tags_owner_id ON tags(owner_id)")
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_tags_name ON tags(name)")
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_tag_aliases_owner_id ON tag_aliases(owner_id)")
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_tag_aliases_alias_name ON tag_aliases(alias_name)"
    )


def _repoint_stale_tag_references(conn) -> None:
    """Let posts and implications take tags again where a migration once broke them."""
    # For an install that already ran an earlier, buggy build of
    # _make_tags_private() (one that didn't know about post_tags and
    # tag_implications - see the comment there). That build left "tags" itself
    # fine, but post_tags.tag_id and tag_implications.antecedent_id/
    # consequent_id still say "REFERENCES tags_old(id)" in their stored
    # schema - a table that no longer exists, since it was dropped at the
    # end of that migration (which is also what silently cascade-deleted
    # every row of both tables at that moment). The dangling reference then
    # makes every subsequent INSERT into either table fail outright with
    # "no such table: main.tags_old" under PRAGMA foreign_keys=ON, so a post
    # or an implication can never regain a tag. This runs unconditionally
    # (not gated on a missing owner_id, since an install this happened to
    # already has them all) and just repoints the schema at the
    # live "tags" table - it cannot recover rows already lost to the
    # cascade, only stop the ongoing breakage.
    if _references_tags_old(conn, "post_tags"):
        conn.exec_driver_sql("DROP TABLE IF EXISTS post_tags_old")
        conn.exec_driver_sql("ALTER TABLE post_tags RENAME TO post_tags_old")
        conn.exec_driver_sql(CREATE_POST_TAGS)
        conn.exec_driver_sql(
            "INSERT INTO post_tags (post_id, tag_id) SELECT post_id, tag_id FROM post_tags_old"
        )
        conn.exec_driver_sql("DROP TABLE post_tags_old")

    if _references_tags_old(conn, "tag_implications"):
        conn.exec_driver_sql("DROP TABLE IF EXISTS tag_implications_old")
        conn.exec_driver_sql("ALTER TABLE tag_implications RENAME TO tag_implications_old")
        conn.exec_driver_sql(CREATE_TAG_IMPLICATIONS)
        conn.exec_driver_sql(
            "INSERT INTO tag_implications (id, antecedent_id, consequent_id) "
            "SELECT id, antecedent_id, consequent_id FROM tag_implications_old"
        )
        conn.exec_driver_sql("DROP TABLE tag_implications_old")


def _references_tags_old(conn, table: str) -> bool:
    row = conn.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:t", {"t": table}
    ).fetchone()
    return bool(row) and "tags_old" in row[0]


def _assign_unowned_rows(conn) -> None:
    # Legacy backfill: an install that already had users before this
    # migration ran left its tags/categories/aliases owner_id NULL (they
    # used to be one instance-wide vocabulary), and its sync history without a
    # user. Assign them to the earliest
    # admin, mirroring what add_first_admin() does for posts/pools on a
    # single-user install's first-ever bootstrap. A no-op once applied (and
    # a no-op before any user exists - add_first_admin() seeds fresh rows then).
    has_users = conn.exec_driver_sql("SELECT COUNT(*) FROM users").scalar()
    if has_users:
        legacy_owner = conn.exec_driver_sql(
            "SELECT id FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1"
        ).scalar()
        if legacy_owner is None:
            legacy_owner = conn.exec_driver_sql("SELECT id FROM users ORDER BY id LIMIT 1").scalar()
        if legacy_owner is not None:
            for table in ("tags", "tag_categories", "tag_aliases"):
                conn.exec_driver_sql(
                    f"UPDATE {table} SET owner_id = {int(legacy_owner)} WHERE owner_id IS NULL"
                )
            conn.exec_driver_sql(f"UPDATE sync_log SET user_id = {int(legacy_owner)} WHERE user_id IS NULL")


def _make_favorites_per_user(conn) -> None:
    # favorites: was UNIQUE(post_id) system-wide; multi-user needs
    # UNIQUE(post_id, user_id) so each user favorites independently. SQLite
    # compiles a column-level unique=True into a table constraint that can't
    # be altered directly, so this rebuilds the table instead of ALTERing it.
    if _column_exists(conn, "favorites", "user_id"):
        return
    conn.exec_driver_sql("ALTER TABLE favorites RENAME TO favorites_old")
    conn.exec_driver_sql(
        """
        CREATE TABLE favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            user_id INTEGER REFERENCES users(id),
            created_at DATETIME,
            UNIQUE(post_id, user_id)
        )
        """
    )
    conn.exec_driver_sql(
        "INSERT INTO favorites (id, post_id, user_id, created_at) "
        "SELECT id, post_id, NULL, created_at FROM favorites_old"
    )
    conn.exec_driver_sql("DROP TABLE favorites_old")
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_favorites_user_id ON favorites(user_id)"
    )


def _give_follows_ids_of_their_own(conn) -> None:
    """SQLite gave the id of a deleted follow to the next one. Only a new table can stop that."""
    made = conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'booru_follows'").scalar()
    if "AUTOINCREMENT" in made.upper():
        return
    # What names it goes first and comes back last: dropping a table deletes what refers to its rows.
    tables = (BooruFollow.__table__, BooruNewPost.__table__)
    for table in tables:
        conn.exec_driver_sql(f"CREATE TEMP TABLE kept_{table.name} AS SELECT * FROM {table.name}")
    for table in reversed(tables):
        conn.exec_driver_sql(f"DROP TABLE {table.name}")
    for table in tables:
        table.create(conn)
        columns = ", ".join(column.name for column in table.columns)
        conn.exec_driver_sql(f"INSERT INTO {table.name} ({columns}) SELECT {columns} FROM kept_{table.name}")
        conn.exec_driver_sql(f"DROP TABLE kept_{table.name}")


def _recount_tag_usage(conn) -> None:
    """Once per database: set every tag's usage_count from post_tags.

    Tag edits that arrived through sync used to add to the count without taking
    the old tags off it. The mark commits together with the counts, so an
    interrupted run is repeated.
    """
    if data_repair_done(conn, USAGE_RECOUNTED):
        return
    # Only rows that are wrong are written. Needs ix_post_tags_tag_id.
    conn.exec_driver_sql(
        """
        UPDATE tags SET usage_count = (SELECT COUNT(*) FROM post_tags WHERE tag_id = tags.id)
        WHERE usage_count IS NOT (SELECT COUNT(*) FROM post_tags WHERE tag_id = tags.id)
        """
    )
    mark_data_repair_done(conn, USAGE_RECOUNTED)


def _index_ai_analysis(conn) -> None:
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_post_ai_analysis_post_id ON post_ai_analysis(post_id)"
    )
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_post_ai_analysis_profile ON post_ai_analysis(profile)"
    )
    conn.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_post_ai_analysis_model_id ON post_ai_analysis(model_id)"
    )
    # Search used to need the exact spacing of the text; such rows do not start with a space.
    # Once per database: looking for them reads every analysis.
    if not data_repair_done(conn, ANALYSIS_WORDS_SPACED):
        older = conn.exec_driver_sql("SELECT id, search_text FROM post_ai_analysis WHERE search_text NOT LIKE ' %'").fetchall()
        if older:
            conn.exec_driver_sql(
                "UPDATE post_ai_analysis SET search_text = ? WHERE id = ?",
                [(searchable_words(words), row_id) for row_id, words in older],
            )
        mark_data_repair_done(conn, ANALYSIS_WORDS_SPACED)
    try:
        # Written by older versions and never read.
        conn.exec_driver_sql("DROP TABLE IF EXISTS post_ai_analysis_fts")
    except DBAPIError:  # this SQLite has no FTS5, so it cannot open the table to drop it
        pass
