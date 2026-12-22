"""What a search query means: its tags and filters as conditions on posts."""
import operator
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from sqlalchemy import false, func, not_, or_, select

from ..core import normalize_tag
from ..models import Favorite, PoolPost, Post, PostTag, Tag


class TokenType(Enum):
    TAG = "tag"
    NEGATED_TAG = "negated_tag"
    OR = "or"
    FILTER = "filter"
    NEGATED_FILTER = "negated_filter"


@dataclass
class Token:
    type: TokenType
    value: str
    filter_key: Optional[str] = None
    filter_op: Optional[str] = None


FILTER_KEYS = {
    "rating",
    "safety",
    "width",
    "height",
    "fav",
    "favorite",
    "pool",
    "type",
    "sort",
    "hash",
    "md5",
    "sha256",
}


_BARE_HASH_RE = re.compile(r"^(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{64})$")
_HASH_PREFIX_RE = re.compile(r"^[0-9a-fA-F]{8,64}$")


_COMPARISONS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "=": operator.eq}


def _is_filter_key(key: str) -> bool:
    return key.lower() in FILTER_KEYS


def _parse_filter(part: str, token_type: TokenType) -> Token | None:
    key, _, value = part.partition(":")
    if not key or not _is_filter_key(key):
        return None

    op = next((op for op in (">=", "<=", ">", "<") if value.startswith(op)), None)
    return Token(token_type, value[len(op or ""):], filter_key=key.lower(), filter_op=op or "=")


def tokenize(query: str) -> list[Token]:
    """Tokenize search query into tokens."""
    tokens = []
    parts = query.split()

    for i, part in enumerate(parts):
        # Check for OR operator
        if part.upper() == "OR" and i > 0 and i < len(parts) - 1:
            tokens.append(Token(TokenType.OR, "OR"))
        # Check for negated filter (e.g., -safety:unsafe)
        elif part.startswith("-") and ":" in part[1:]:
            token = _parse_filter(part[1:], TokenType.NEGATED_FILTER)
            tokens.append(token or Token(TokenType.NEGATED_TAG, part[1:]))
        # Check for negated tag
        elif part.startswith("-"):
            tokens.append(Token(TokenType.NEGATED_TAG, part[1:]))
        # A complete MD5 or SHA-256 pasted into the search bar is a hash
        # lookup, not a very improbable tag name. Short prefixes remain tags
        # unless the user opts in with hash: so ordinary hexadecimal-looking
        # tags do not unexpectedly change meaning.
        elif _BARE_HASH_RE.fullmatch(part):
            tokens.append(Token(TokenType.FILTER, part, filter_key="hash", filter_op="="))
        # Check for filter (key:value)
        elif ":" in part:
            token = _parse_filter(part, TokenType.FILTER)
            tokens.append(token or Token(TokenType.TAG, part))
        # Regular tag
        else:
            tokens.append(Token(TokenType.TAG, part))

    return tokens


def build_conditions(
    query: str,
    alias_map: dict[str, str] | None = None,
    current_user_id: int | None = None,
) -> list:
    """Translate a search query into a list of SQLAlchemy WHERE conditions.

    ``alias_map`` maps a normalized tag alias (e.g. "sango_pokemon") to its
    canonical target tag name (e.g. "coral_pokemon"), from ``search._alias_target_map()``.
    Without it, searching an alias someone typed instead of the tag it merges
    into would silently return nothing.

    ``current_user_id`` scopes the ``fav:`` filter to that user's own
    favorites (each user favorites independently now), not the whole table.
    """
    # Every group must match, and a group matches when any of its conditions
    # does. OR puts the next tag or filter in the group of the last one; a
    # negated term always stands alone, on either side of an OR, so the
    # gallery's -safety: boxes still apply after an unfinished "a OR".
    groups: list[list] = []
    joinable = joining = False
    for token in tokenize(query):
        if token.type == TokenType.OR:
            joining = joinable
            continue
        if token.type in (TokenType.TAG, TokenType.NEGATED_TAG):
            condition = _post_has_tag_name_like(token.value, alias_map)
        else:
            condition = apply_filter(token, current_user_id)
        if condition is None:
            continue
        negated = token.type in (TokenType.NEGATED_TAG, TokenType.NEGATED_FILTER)
        if negated:
            groups.append([not_(condition)])
        elif joining:
            groups[-1].append(condition)
        else:
            groups.append([condition])
        joinable, joining = not negated, False

    # Soft-deleted posts never match.
    return [Post.deleted_at.is_(None), *(or_(*group) for group in groups)]


def plain_words(query: str) -> list[str]:
    tokens = tokenize(query)
    words = []
    for token in tokens:
        if token.type == TokenType.TAG:
            value = token.value.strip().lower()
            if value:
                words.append(value)
            continue
        if token.type in {TokenType.FILTER, TokenType.NEGATED_FILTER} and token.filter_key == "safety":
            continue
        return []
    if not words:
        return []
    return [word for word in words if len(word) >= 2]


def fuzzy_name_match(column, normalized: str):
    """Match ``column`` against a normalized value, ignoring booru qualifiers.

    ``sango`` matches a stored ``sango_pokemon`` the same way a plain word
    matches one segment of a qualified tag name - shared by tag-name matching
    and by alias lookups, so an unqualified search word can also resolve an
    alias like "sango_pokemon" -> "coral_pokemon".
    """
    # "_<name>_" contains "_<term>_" exactly when the name equals the term,
    # starts with "term_", ends with "_term" or contains "_term_" - the same
    # four cases as before, but one instr() per row instead of four
    # lower()+LIKE evaluations (about 3x faster over every tag).
    return func.instr("_" + func.lower(column) + "_", f"_{normalized}_") > 0


def searched_tag(normalized: str, alias_map: dict[str, str] | None):
    """Tags matching the searched name, plus the target of an alias it matches.

    The alias adds to the search rather than replacing it: aliases match
    fuzzily, so the series "tensei_goblin" also finds the alias
    "eirene_tensei_goblin" of one character, which must not hide the series.
    """
    condition = fuzzy_name_match(Tag.name, normalized)
    target = (alias_map or {}).get(normalized)
    if target and target != normalized:
        return or_(condition, fuzzy_name_match(Tag.name, target))
    return condition


def _post_has_tag_name_like(value: str, alias_map: dict[str, str] | None = None):
    normalized = normalize_tag(value)
    if not normalized:
        return None
    # Resolve the matching tag ids first, then their posts through
    # ix_post_tags_tag_id. Written as a join, SQLite may instead walk every
    # post_tags row and test the tag condition once per row (~1 s per term).
    tag_ids = select(Tag.id).where(searched_tag(normalized, alias_map))
    return Post.id.in_(select(PostTag.c.post_id).where(PostTag.c.tag_id.in_(tag_ids)))


def searched_tag_names(tokens: list[Token]) -> set[str]:
    return {
        normalize_tag(token.value)
        for token in tokens
        if token.type in (TokenType.TAG, TokenType.NEGATED_TAG)
    }


def safety_filters(query: str) -> str:
    """Just the query's safety: filters, which semantic expansion must keep.

    The gallery's rating checkboxes add -safety:<rating> to every search, and
    semantic expansion replaces the plain conditions wholesale - so without
    this, unticking a rating did nothing as soon as a tag was in the box.
    """
    kept = []
    for part in (query or "").split():
        key, sep, _ = part.lstrip("-").partition(":")
        if sep and key.lower() == "safety":
            kept.append(part)
    return " ".join(kept)


def apply_filter(token: Token, current_user_id: int | None = None):
    """Apply a filter token to the query."""
    key = token.filter_key
    value = token.value

    if key == "rating" or key == "safety":
        return Post.safety == value

    elif key in ("width", "height"):
        try:
            return _COMPARISONS[token.filter_op](getattr(Post, key), int(value))
        except ValueError:
            return None

    elif key == "fav" or key == "favorite":
        # Each user favorites independently, so this always means "favorited
        # by *me*", never anyone who has ever favorited the post.
        own_favorites = select(Favorite.post_id).where(Favorite.user_id == current_user_id)
        if value.lower() in ("true", "yes", "1"):
            return Post.id.in_(own_favorites)
        else:
            return not_(Post.id.in_(own_favorites))

    elif key == "pool":
        try:
            pool_id = int(value)
            return Post.id.in_(select(PoolPost.post_id).where(PoolPost.pool_id == pool_id))
        except ValueError:
            return None

    elif key == "type":
        if value == "image":
            return Post.extension.in_([".jpg", ".jpeg", ".png", ".webp"])
        elif value == "gif":
            return Post.extension == ".gif"
        elif value == "video":
            return Post.extension.in_([".webm", ".mp4"])

    elif key in ("hash", "md5", "sha256"):
        normalized = str(value or "").strip().lower()
        if not _HASH_PREFIX_RE.fullmatch(normalized):
            # Invalid explicit filters must return no posts rather than being
            # silently ignored and exposing the entire library.
            return false()
        if key == "md5" and len(normalized) != 32:
            return false()

        external_hash = or_(
            func.lower(Post.filename).like(f"%{normalized}%"),
            func.lower(func.coalesce(Post.source, "")).like(f"%{normalized}%"),
        )
        if key == "md5":
            # NekoBooru stores content SHA-256, but booru downloads commonly
            # preserve the remote MD5 in sample_<md5>.jpg or the source URL.
            return external_hash

        content_hash = func.lower(Post.sha256).like(f"{normalized}%")
        return or_(content_hash, external_hash)

    # sort: is a request parameter; typed into the search it filters nothing.
    return None
