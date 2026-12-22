"""Signing a request to object storage: AWS Signature Version 4, in the Authorization header."""
from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from datetime import datetime
from urllib.parse import quote, urlsplit

EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


def query_string(query: Mapping[str, str]) -> str:
    """As it has to be signed, so also as it has to be sent."""
    return "&".join(sorted(f"{quote(name, safe='~')}={quote(value, safe='~')}" for name, value in query.items()))


def signed_headers(
    method: str,
    url: str,
    headers: Mapping[str, str],
    payload_sha256: str,
    *,
    key_id: str,
    secret: str,
    region: str,
    at: datetime,
) -> dict[str, str]:
    """``headers`` and those that sign them. ``url`` is quoted, its query as query_string() makes it; ``at`` is UTC."""
    parts = urlsplit(url)
    time = at.strftime("%Y%m%dT%H%M%SZ")
    scope = f"{time[:8]}/{region}/s3/aws4_request"
    result = {**headers, "x-amz-date": time, "x-amz-content-sha256": payload_sha256}
    signed = sorted({"host": parts.netloc, **{name.lower(): " ".join(value.split()) for name, value in result.items()}}.items())
    names = ";".join(name for name, _ in signed)
    request = "\n".join([
        method, parts.path or "/", parts.query, *(f"{name}:{value}" for name, value in signed), "", names, payload_sha256,
    ])
    text = "\n".join(["AWS4-HMAC-SHA256", time, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = f"AWS4{secret}".encode()
    for step in (*scope.split("/"), text):
        signature = hmac.new(key, step.encode(), hashlib.sha256)
        key = signature.digest()
    result["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={names}, Signature={signature.hexdigest()}"
    )
    return result
