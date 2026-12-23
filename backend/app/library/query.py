"""What a search query means: its tags and filters as conditions on posts."""
import operator
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from sqlalchemy import ColumnElement, and_, false, func, not_, or_, select, union

from ..core import normalize_tag
from ..media import EXTENSIONS_BY_TYPE
from ..models import Favorite, PoolPost, Post, PostTag, Tag
from .lookup import among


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


# What an account has of its own: nothing a visitor can ask about.
ACCOUNT_KEYS = {"fav", "favorite", "pool"}

_HASH_KEYS = {"hash", "md5", "sha256"}

_BARE_HASH_RE = re.compile(r"^(?:[0-9a-fA-F]{32}|[0-9a-fA-F]{64})$")
_HASH_PREFIX_RE = re.compile(r"^[0-9a-f]{8,64}$")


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
    tag_ids: dict[str, list[int]],
    hash_ids: dict[tuple[str, str], list[int]],
    current_user_id: int | None = None,
) -> list:
    """Translate a search query into a list of SQLAlchemy WHERE conditions.

    ``tag_ids`` holds the ids of the tags each of ``searched_tag_names()``
    matches, from ``search._matching_tag_ids()``; ``hash_ids`` the ids of the
    posts each of ``searched_hashes()`` matches.

    ``current_user_id`` scopes the ``fav:`` filter to that user's own
    favorites (each user favorites independently now), not the whole table.
    """
    # Every group must match, and a group matches when any of its conditions
    # does. OR puts the next term in the group of the last one, negated or not:
    # "-cat OR dog" is whatever has no cat or has a dog.
    groups: list[list] = []
    joining = False
    for token in tokenize(query):
        if token.type == TokenType.OR:
            joining = bool(groups)
            continue
        if token.type in (TokenType.TAG, TokenType.NEGATED_TAG):
            condition = _post_has_searched_tag(token.value, tag_ids)
        else:
            condition = apply_filter(token, hash_ids, current_user_id)
        if condition is None:
            continue
        if token.type in (TokenType.NEGATED_TAG, TokenType.NEGATED_FILTER):
            condition = not_(condition)
        if joining:
            groups[-1].append(condition)
        else:
            groups.append([condition])
        joining = False

    # Soft-deleted posts never match.
    return [Post.deleted_at.is_(None), *(or_(*group) for group in groups)]


def not_hidden(hide: str) -> list[ColumnElement[bool]]:
    """The gallery's rating boxes, as HIDE_PATTERN has them. Beside the query, so that no OR in it reaches them."""
    return [Post.safety.not_in(hide.split(","))] if hide else []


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
    return words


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
    # lower()+LIKE evaluations (about 3x faster over every tag). The plain LIKE
    # first rules out nearly every row without building a string for it.
    return and_(
        column.contains(normalized, autoescape=True),
        func.instr("_" + func.lower(column) + "_", f"_{normalized}_") > 0,
    )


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


def _post_has_searched_tag(value: str, tag_ids: dict[str, list[int]]):
    normalized = normalize_tag(value)
    if not normalized:
        return None
    # "+ 0" keeps SQLite from looking up each tagged post's row on its own:
    # going through ix_posts_listing once is several times faster for a common tag.
    return (Post.id + 0).in_(select(PostTag.c.post_id).where(PostTag.c.tag_id.in_(among(tag_ids[normalized]))))


def searched_tag_names(tokens: list[Token]) -> set[str]:
    names = {
        normalize_tag(token.value)
        for token in tokens
        if token.type in (TokenType.TAG, TokenType.NEGATED_TAG)
    }
    return {name for name in names if name}


def _searched_hash(token: Token) -> tuple[str, str] | None:
    """What a hash filter looks for, as (kind, digits); None when that is no hash.

    ``hash`` is either kind: 32 digits are a whole MD5 as well as the start of a SHA-256.
    """
    digits = token.value.strip().lower()
    if not _HASH_PREFIX_RE.fullmatch(digits):
        return None
    if token.filter_key == "md5" and len(digits) != 32:
        return None
    return token.filter_key, digits


def searched_hashes(tokens: list[Token]) -> set[tuple[str, str]]:
    return {found for token in tokens if token.filter_key in _HASH_KEYS and (found := _searched_hash(token))}


def posts_with_hash(
    kind: str, digits: str, *, named: bool = True, changeable: ColumnElement[bool] | None = None
):
    """SELECT the ids of the posts with this hash, their file's own or, if ``named``, one they came with.

    ``changeable``: the posts the user may change. Only of those are the original name and the hashes from
    before the hidden details were taken out searched too: nobody else is shown them, and a search must not tell.
    """
    own = []
    if kind in ("hash", "md5") and len(digits) == 32:
        own.append(Post.md5 == digits)
        if changeable is not None:
            own.append(and_(Post.original_md5 == digits, changeable))
    if kind in ("hash", "sha256"):
        own.append(_starts_with(Post.sha256, digits))
        if changeable is not None:
            own.append(and_(_starts_with(Post.original_sha256, digits), changeable))
    # Booru downloads commonly keep the hash of the original in sample_<md5>.jpg or the source
    # URL. No index helps to find it there, so this reads every post - also when the file's own
    # hash matched, for another post may be a copy of that one.
    if named:
        pattern = f"%{digits}%"
        came_with = [Post.filename.like(pattern), Post.source.like(pattern)]
        if changeable is not None:
            came_with.append(and_(Post.original_name.like(pattern), changeable))
        own.append(or_(*came_with))
    # One SELECT each, so that every hash is found through its own index.
    return union(*(select(Post.id).where(condition) for condition in own or [false()]))


def _starts_with(column, digits: str) -> ColumnElement[bool]:
    return and_(column >= digits, column < f"{digits}g")  # "g" comes after every digit


def safety_filters(query: str) -> str:
    """Just the query's safety: filters, which semantic expansion must keep.

    It replaces the plain conditions wholesale, and clients from before
    ``hide`` add -safety:<rating> for every unticked rating - so without this,
    unticking one did nothing as soon as a tag was in the box.
    """
    kept = []
    for part in (query or "").split():
        key, sep, _ = part.lstrip("-").partition(":")
        if sep and key.lower() == "safety":
            kept.append(part)
    return " ".join(kept)


def apply_filter(token: Token, hash_ids: dict[tuple[str, str], list[int]], current_user_id: int | None = None):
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
        if value in EXTENSIONS_BY_TYPE:
            return Post.extension.in_(EXTENSIONS_BY_TYPE[value])

    elif key in _HASH_KEYS:
        searched = _searched_hash(token)
        if searched is None:
            # Invalid explicit filters must return no posts rather than being
            # silently ignored and exposing the entire library.
            return false()
        return Post.id.in_(among(hash_ids[searched]))

    # sort: is a request parameter; typed into the search it filters nothing.
    return None
