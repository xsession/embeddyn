"""Files from the makers' sites: fetched once over https, checked, and kept."""
from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) datasheet-fetch/1.0"
LIMIT = 120_000_000


class FetchError(OSError):
    """The address gave nothing usable. ``status`` is the HTTP code, 0 without an answer."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def data_dir() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir


def cache_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_CACHE_DIR")
    return Path(configured).expanduser() if configured else data_dir() / "cache" / "boards"


def check(url: str) -> str:
    """The address when it is one to fetch: http(s) to a public host."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.port not in (None, 80, 443):
        raise FetchError(f"{url}: not a web address to fetch")
    if urllib.request.getproxies().get(parts.scheme):      # the proxy looks the name up, and this computer may not be able to
        return url
    try:
        found = {item[4][0] for item in socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)}
    except OSError as error:
        raise FetchError(f"{parts.hostname}: {error}") from None
    if any(not ipaddress.ip_address(address.split("%")[0]).is_global for address in found):
        raise FetchError(f"{parts.hostname}: an address of a private network")
    return url


class _Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):   # noqa: ANN001, ANN201
        check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_Redirects())


def fetch(url: str, timeout: float = 60.0, limit: int = LIMIT) -> tuple[bytes, str, str]:
    """(content, type, final address)."""
    quoted = urllib.parse.quote(check(url), safe="%/:=&?~#+!$,;'@()*[]")
    for attempt in (1, 2):
        try:
            with _OPENER.open(urllib.request.Request(quoted, headers={"User-Agent": AGENT, "Accept": "*/*"}), timeout=timeout) as answer:
                content = answer.read(limit + 1)
                if len(content) > limit:
                    raise FetchError(f"{url}: larger than {limit // 1_000_000} MB")
                return content, answer.headers.get_content_type(), answer.geturl()
        except urllib.error.HTTPError as error:
            if error.code in (500, 502, 503, 504) and attempt == 1:
                time.sleep(1.0)
                continue
            raise FetchError(f"{url}: the site answers {error.code} {error.reason}", error.code) from None
        except FetchError:
            raise
        except (OSError, ValueError) as error:             # no network, a timeout, a broken answer
            if attempt == 2:
                raise FetchError(f"{urllib.parse.urlsplit(url).hostname}: {getattr(error, 'reason', None) or error}") from None
    raise AssertionError


def cached(url: str, missing_ok: bool = False) -> bytes | None:
    """The content of an address that never changes (a file at a commit)."""
    parts = urllib.parse.urlsplit(url)
    name = re.sub(r"[^\w.-]+", "_", parts.path.rsplit("/", 1)[-1])[-60:]
    path = cache_dir() / (parts.hostname or "x") / f"{hashlib.sha256(url.encode()).hexdigest()[:16]}-{name}"
    if path.is_file():
        return path.read_bytes() or None
    try:
        content = fetch(url, limit=20_000_000)[0]
    except FetchError as error:
        if error.status != 404 or not missing_ok:
            raise
        content = b""
    write(path, content)
    return content or None


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.part")
    temporary.write_bytes(content)
    os.replace(temporary, path)
