"""One error shape for every embeddyn HTTP service (docs/SYSTEM_WORKBENCH.md, step P0).

The Lab answered ``{"error": "..."}`` and the Local Studio ``{"detail": "..."}``; a client of both had to know which
it was talking to. Both now answer *problem details* (RFC 9457, ``application/problem+json``)::

    {"type": "about:blank", "title": "Not Found", "status": 404, "detail": "unknown part 'x'",
     "error": "unknown part 'x'"}

``detail`` is always a string a person can read; ``error`` repeats it for clients written before (the Lab's pages
read ``data.error``). Extra members (``errors`` for a list of validation problems, ``instance`` for the request
path) may follow.
"""
from __future__ import annotations

from http import HTTPStatus
from typing import Any

__all__ = ["CONTENT_TYPE", "problem", "as_problem"]

CONTENT_TYPE = "application/problem+json"


def _title(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "Error"


def problem(status: int, detail: Any, *, title: str | None = None, type: str = "about:blank",  # noqa: A002
            **extra: Any) -> dict[str, Any]:
    """A problem details object; ``detail`` is turned into text."""
    text = detail if isinstance(detail, str) else _text(detail)
    body: dict[str, Any] = {"type": type, "title": title or _title(status), "status": int(status), "detail": text,
                            "error": text}
    body.update({k: v for k, v in extra.items() if v is not None})
    return body


def as_problem(payload: Any, status: int) -> dict[str, Any]:
    """An error body in the old shapes (``{"error"}``, ``{"detail"}``, anything else) as a problem details object;
    other members of the old body are kept."""
    if isinstance(payload, dict) and "status" in payload and "title" in payload and "detail" in payload:
        return payload
    if not isinstance(payload, dict):
        return problem(status, payload)
    rest = {k: v for k, v in payload.items() if k not in {"error", "detail"}}
    message = payload.get("error", payload.get("detail", ""))
    if not isinstance(message, str) and message is not None:
        rest.setdefault("errors", message)
    return {**problem(status, message if message is not None else _title(status)), **rest}


def _text(detail: Any) -> str:
    """FastAPI's validation list ``[{"loc": [...], "msg": "..."}]`` as one readable line."""
    if isinstance(detail, list):
        parts = []
        for item in detail:
            if isinstance(item, dict):
                where = ".".join(str(p) for p in item.get("loc") or () if p not in {"body", "query", "path"})
                parts.append(f"{where}: {item.get('msg', '')}" if where else str(item.get("msg", item)))
            else:
                parts.append(str(item))
        return "; ".join(parts)
    return "" if detail is None else str(detail)
