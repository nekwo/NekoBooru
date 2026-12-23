"""Serving the built web app, and the headers of everything served."""
from .answer_headers import AnswerHeaders
from .compressed_json import CompressJson
from .frontend import install_frontend
from .origin_secret import RequireOriginSecret
from .other_sites import RefuseOtherSites

__all__ = ["AnswerHeaders", "CompressJson", "RefuseOtherSites", "RequireOriginSecret", "install_frontend"]
