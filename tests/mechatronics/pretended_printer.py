"""A printer in the network for the tests: as much of Moonraker, OctoPrint and PrusaLink as embeddyn asks for, in one small server."""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Printer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 0, key: str = "") -> None:
        super().__init__(("127.0.0.1", port), _Ask)
        self.key, self.state, self.file, self.files, self.asked = key, "standby", "", {}, []

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.server_address[1]}"


class _Ask(BaseHTTPRequestHandler):
    server: Printer

    def log_message(self, *_):
        pass

    def _say(self, made, code=200):
        data = json.dumps(made).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _any(self):
        me, path = self.server, self.path
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        me.asked.append((self.command, path, dict(self.headers)))
        if me.key and self.headers.get("X-Api-Key") != me.key:
            return self._say({}, 401)
        prints, share = me.state == "printing", 0.25 if me.state in ("printing", "paused") else 0
        if path.startswith("/printer/objects/query"):
            return self._say({"result": {"status": {"print_stats": {"state": me.state, "filename": me.file}, "display_status": {"progress": share}, "extruder": {"temperature": 24.6, "target": 210 if prints else 0}, "heater_bed": {"temperature": 23, "target": 60 if prints else 0}}}})
        if path in ("/server/files/upload", "/api/files/local"):
            name = re.search(rb'filename="([^"]+)"', body)[1].decode()
            me.files[name] = body.split(b"application/octet-stream\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
            start = b'name="print"\r\n\r\ntrue' in body
            me.state, me.file = ("printing", name) if start else (me.state, me.file)
            return self._say({"result": {"print_started": start}} if path.startswith("/server") else {"done": True}, 201)
        if path.startswith("/printer/print/"):
            me.state = {"pause": "paused", "resume": "printing", "cancel": "cancelled"}[path.rsplit("/", 1)[1]]
            return self._say({"result": "ok"})
        if path == "/api/job" and self.command == "POST":
            ask = json.loads(body)
            me.state = "standby" if ask["command"] == "cancel" else {"pause": "paused", "resume": "printing"}[ask["action"]]
            return self._say({}, 200)
        if path == "/api/job":
            return self._say({"state": {"printing": "Printing", "paused": "Paused"}.get(me.state, "Operational"), "job": {"file": {"name": me.file or None}}, "progress": {"completion": share * 100}})
        if path == "/api/printer":
            return self._say({"temperature": {"tool0": {"actual": 24.6, "target": 0}, "bed": {"actual": 23, "target": 0}}})
        if path == "/api/v1/status":
            return self._say({"printer": {"state": {"printing": "PRINTING", "paused": "PAUSED"}.get(me.state, "IDLE"), "temp_nozzle": 24.6, "target_nozzle": 0, "temp_bed": 23, "target_bed": 0}, **({"job": {"id": 7, "progress": share * 100}} if me.state in ("printing", "paused") else {})})
        if path.startswith("/api/v1/files/usb/"):
            name = path.rsplit("/", 1)[1]
            me.files[name] = body
            me.state = "printing" if self.headers.get("Print-After-Upload") == "?1" else me.state
            return self._say({}, 201)
        if path.startswith("/api/v1/job/7"):
            me.state = "standby" if self.command == "DELETE" else {"pause": "paused", "resume": "printing"}[path.rsplit("/", 1)[1]]
            return self._say({})
        if path == "/away/api/job":
            self.send_response(302)
            self.send_header("Location", "/api/job")
            self.end_headers()
            return None
        return self._say({}, 404)

    do_GET = do_POST = do_PUT = do_DELETE = _any


if __name__ == "__main__":                            # a printer to try the Slicer tab with: python pretended_printer.py 7125
    Printer(int(sys.argv[1]) if len(sys.argv) > 1 else 7125).serve_forever()
