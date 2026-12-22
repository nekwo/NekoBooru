"""Serving the built web app, and the headers of everything served."""
from .answer_headers import AnswerHeaders
from .compressed_json import CompressJson
from .frontend import install_frontend
from .origin_secret import RequireOriginSecret

__all__ = ["AnswerHeaders", "CompressJson", "RequireOriginSecret", "install_frontend"]
