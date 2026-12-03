import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from embeddyn.local.cli import _studio_running


def test_studio_running_detection() -> None:
    payload = {"status": "ok", "catalog": {"total": 500}}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert _studio_running(url) is True
        payload.clear()
        assert _studio_running(url) is False
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        unused_port = probe.getsockname()[1]
    assert _studio_running(f"http://127.0.0.1:{unused_port}") is False
