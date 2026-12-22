"""Ends with 0 when the server in this container is ready for visitors, else with 1."""
import http.client
import os
import sys

connection = http.client.HTTPConnection("127.0.0.1", int(os.environ.get("NEKO_PORT") or 8772), timeout=4)
try:
    connection.request("GET", "/api/health/ready")
    ready = connection.getresponse().status == 200
except OSError:
    ready = False
sys.exit(0 if ready else 1)
