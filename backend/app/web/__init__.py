"""Serving the built web app."""
from .compressed_json import CompressJson
from .frontend import install_frontend

__all__ = ["CompressJson", "install_frontend"]
