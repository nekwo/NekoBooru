"""What a browser may do with what this server sends."""
from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path

# A stored file, an API answer, an icon: shown when opened by itself, but nothing in it
# runs, whatever type an uploader gave it.
NOTHING_RUNS = (
    "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'unsafe-inline'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
)
NO_FRAMES = "frame-ancestors 'none'"

_PAGE_RULES = (
    "default-src 'self'",
    "script-src 'self'{inline_scripts}",
    "style-src 'self'",
    # Vue's style attributes. A <style> element stays forbidden.
    "style-src-attr 'unsafe-inline'",
    # Pictures and video come straight from the boorus and video sites, whichever they are.
    "img-src 'self' data: blob: http: https:",
    "media-src 'self' blob: http: https:",
    # Boorus asked from the browser, and copying or saving one of their pictures.
    "connect-src 'self' blob: https:",
    # A picture is sent to the online image searches as a form.
    "form-action 'self' https:",
    "object-src 'none'",
    "base-uri 'none'",
    "frame-ancestors 'none'",
)
_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\ssrc\s*=)[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)
_page_policies: dict[tuple[str, int, int], str] = {}


def page_policy(page: Path, stat_result: os.stat_result) -> str:
    """The policy for one page of the build; its own inline scripts are allowed by what is in them."""
    key = (str(page), stat_result.st_mtime_ns, stat_result.st_size)
    policy = _page_policies.get(key)
    if policy is None:
        # A browser hashes a script after reading its line ends as \n, whatever the file holds.
        html = page.read_text(encoding="utf-8")
        hashes = [hashlib.sha256(script.encode()).digest() for script in _INLINE_SCRIPT.findall(html)]
        allowed = "".join(f" 'sha256-{base64.b64encode(digest).decode()}'" for digest in hashes)
        _page_policies.clear()
        policy = _page_policies[key] = "; ".join(_PAGE_RULES).format(inline_scripts=allowed)
    return policy
