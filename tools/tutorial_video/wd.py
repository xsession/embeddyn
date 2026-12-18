"""Minimal W3C WebDriver client (geckodriver) for scripted recordings: no third-party packages."""
import base64, json, os, time, urllib.request, urllib.error

class WebDriverError(RuntimeError):
    pass

class Session:
    def __init__(self, base=os.environ.get("GECKODRIVER_URL", "http://localhost:4455"), width=1600, height=900, headless=True):
        self.base = base
        args = (["-headless"] if headless else []) + [f"--width={width}", f"--height={height}"]
        profile = os.environ.get("TUTVID_FF_PROFILE")   # a profile folder of your own (a snap Firefox needs one it may read)
        if profile:
            os.makedirs(profile, exist_ok=True)
            args += ["-profile", profile]
        caps = {"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": args,
                "prefs": {"layout.css.devPixelsPerPx": "1.0", "ui.prefersReducedMotion": 0}}}}}
        self.id = self._req("POST", "/session", caps)["sessionId"]
        self.set_viewport(width, height)

    def _req(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.load(r)["value"]
        except urllib.error.HTTPError as e:
            raise WebDriverError(e.read().decode()[:2000]) from None

    def cmd(self, method, path, body=None):
        return self._req(method, f"/session/{self.id}{path}", body)

    def set_viewport(self, width, height):
        self.cmd("POST", "/window/rect", {"width": width, "height": height})
        w, h = self.js("return [innerWidth, innerHeight]")
        self.cmd("POST", "/window/rect", {"width": 2 * width - w, "height": 2 * height - h})

    def get(self, url):
        self.cmd("POST", "/url", {"url": url})

    def js(self, script, *args):
        return self.cmd("POST", "/execute/sync", {"script": script, "args": list(args)})

    def js_async(self, script, *args):
        """script gets its arguments and a callback as the last one: call it with the result."""
        return self.cmd("POST", "/execute/async", {"script": script, "args": list(args)})

    def screenshot(self):
        return base64.b64decode(self.cmd("GET", "/screenshot"))

    def frame(self, index):
        """Switch into an iframe (an element reference or None for the top document)."""
        self.cmd("POST", "/frame", {"id": index})

    def element(self, css):
        return self.cmd("POST", "/element", {"using": "css selector", "value": css})

    def actions(self, steps, kind="pointer"):
        if kind == "pointer":
            src = {"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": steps}
        else:
            src = {"type": "key", "id": "kbd", "actions": steps}
        self.cmd("POST", "/actions", {"actions": [src]})

    def quit(self):
        try:
            self._req("DELETE", f"/session/{self.id}")
        except Exception:
            pass


def attach(session_id, base=os.environ.get("GECKODRIVER_URL", "http://localhost:4455")):
    s = Session.__new__(Session)
    s.base, s.id = base, session_id
    return s
