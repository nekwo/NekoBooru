"""A web server on this machine that stands in for another site (not a test module itself)."""
import http.server
import threading

_STOP_SECONDS = 30


class LocalSite(http.server.ThreadingHTTPServer):
    """Answers with ``handler`` from start() to stop(), on a free port."""

    timeout = 0.1  # how often it looks whether it is to stop

    def __init__(self, handler, address="127.0.0.1"):
        super().__init__((address, 0), handler)
        self._stopping = threading.Event()
        self._serving = threading.Thread(target=self._serve, daemon=True)

    def start(self):
        self._serving.start()

    def _serve(self):
        # Not serve_forever(): its shutdown() waits without a limit. On a computer short of memory the
        # thread for a request may end before it runs, and then Thread.start() here never returns.
        while not self._stopping.is_set():
            self.handle_request()

    def stop(self):
        self._stopping.set()
        self._serving.join(_STOP_SECONDS)
        self.server_close()
        if self._serving.is_alive():
            raise AssertionError(f"The test's own web server did not stop within {_STOP_SECONDS} seconds")
