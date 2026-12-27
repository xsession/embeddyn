"""The model behind the Lab's assistant: which one, and one question to it, with tools and while it writes.

Providers, as in the Chrono Git client:

* ``network``: an OpenAI-compatible server: LM Studio (the default address), llama.cpp's llama-server, vLLM, LocalAI;
* ``llamacpp``: llama-server run by embeddyn itself (:mod:`embeddyn.agents.llama`);
* ``ollama``: an Ollama server;
* ``claude``: Anthropic's API; the project and the questions leave this computer, so only once it is chosen;
* ``off``.

The settings are in ``ai.json`` of the Lab's data folder, readable by its owner only. A key in it is never given back to the page.
Standard library only.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

PROVIDERS = ("off", "network", "llamacpp", "ollama", "claude")
CLAUDE_MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2")
CLAUDE_URL = "https://api.anthropic.com"
DEFAULTS: dict[str, Any] = {
    "provider": "off", "net_url": "http://127.0.0.1:1234", "net_model": "", "ollama_url": "http://127.0.0.1:11434", "ollama_model": "",
    "claude_model": CLAUDE_MODELS[0], "context": 32768, "temperature": 0.3, "max_steps": 40, "instructions": "",
    "llama_binary": "", "models_dir": "", "llama_model": "", "llama_port": 8092, "llama_gpu_layers": None, "llama_args": "", "llama_autostart": True}
SECRETS = ("net_key", "claude_key")
LIMITS = {"context": (4096, 1048576), "max_steps": (1, 200), "llama_port": (1024, 65535), "llama_gpu_layers": (0, 999), "temperature": (0.0, 2.0)}
_file_lock = threading.Lock()


class ModelError(RuntimeError):
    """No answer from the model; the text says why, for the user."""


# settings -------------------------------------------------------------------------------------------------------------
def settings_file() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "ai.json"


def stored() -> dict[str, Any]:
    """Every setting, the keys too: only for this process."""
    try:
        held = json.loads(settings_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = {}
    held = held if isinstance(held, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in held.items() if k in DEFAULTS or k in SECRETS}}


def shown() -> dict[str, Any]:
    """The settings for the page: of a key only that there is one."""
    held = stored()
    return {**{k: held[k] for k in DEFAULTS}, **{f"{k}_saved": bool(held.get(k)) for k in SECRETS}, "providers": PROVIDERS, "claude_models": CLAUDE_MODELS,
            "claude_key_in_environment": bool(os.environ.get("ANTHROPIC_API_KEY")), "file": str(settings_file())}


def address(value: str, label: str) -> str:
    """A server's address without a closing slash and without ``/v1``, which is added here."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"{label} must look like http://127.0.0.1:1234")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError(f"{label}: only the address itself; a key has its own field")
    return re.sub(r"/v1$", "", value.strip().rstrip("/"))


def save(values: dict[str, Any]) -> dict[str, Any]:
    """Keep the given settings. A key: text keeps it, None removes it, an empty text leaves it as it is."""
    with _file_lock:
        held = stored()
        for key, value in values.items():
            if key in SECRETS:
                if value is None:
                    held.pop(key, None)
                elif str(value).strip():
                    if re.search(r"\s", str(value).strip()) or not str(value).strip().isascii():
                        raise ValueError("a key has no spaces and no special letters")
                    held[key] = str(value).strip()
                continue
            if key not in DEFAULTS:
                raise ValueError(f"no setting {key}")
            if key == "provider" and value not in PROVIDERS:
                raise ValueError(f"provider must be one of {', '.join(PROVIDERS)}")
            if key in ("net_url", "ollama_url"):
                value = address(str(value or DEFAULTS[key]), "the server's address")
            elif key in LIMITS:
                if value in (None, ""):
                    value = DEFAULTS[key]
                else:
                    low, high = LIMITS[key]
                    value = float(value) if key == "temperature" else int(value)
                    if not low <= value <= high:
                        raise ValueError(f"{key.replace('_', ' ')} must be from {low} to {high}")
            elif key == "llama_autostart":
                value = bool(value)
            else:
                value = str(value or "").strip()
                if key in ("llama_binary", "models_dir") and value:
                    value = str(Path(value).expanduser())
                    if not os.path.isabs(value):
                        raise ValueError(f"{key.replace('_', ' ')} must be a full path")
                if len(value) > 8000:
                    raise ValueError("at most 8000 characters")
            held[key] = value
        file = settings_file()
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_name(f"{file.name}.{uuid.uuid4().hex[:8]}")
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            json.dump(held, out, indent=2)
        os.replace(part, file)
    return shown()


# talking to a server --------------------------------------------------------------------------------------------------
class Stop:
    """Ends an answer that is being written: the connection is closed, so that the server stops working on it."""

    def __init__(self) -> None:
        self.asked, self._socket, self._lock = False, None, threading.Lock()

    def hold(self, sock: socket.socket | None) -> None:
        """The socket itself: http.client forgets it as soon as an answer begins that ends with the connection."""
        with self._lock:
            self._socket = sock
        if self.asked:
            self.now()

    def now(self) -> None:
        with self._lock:
            self.asked, sock = True, self._socket
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _message(body: bytes, status: int) -> str:
    try:
        error = json.loads(body).get("error")
        text = error if isinstance(error, str) else (error or {}).get("message")
        if text:
            return str(text)[:400]
    except (ValueError, AttributeError):
        pass
    return f"HTTP {status}"


def _lines(base: str, path: str, body: Any = None, headers: dict[str, str] | None = None, timeout: float = 600, stop: Stop | None = None) -> Iterator[str]:
    """The lines of an answer, as they come. A redirect is not followed, so that a key goes to the chosen server only."""
    parts = urlsplit(base)
    kind = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    connection = kind(parts.hostname or "", parts.port, timeout=timeout)
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    try:
        connection.connect()
        if stop is not None:
            stop.hold(connection.sock)
        connection.request("GET" if data is None else "POST", parts.path.rstrip("/") + path, data, {"Content-Type": "application/json", **(headers or {})})
        answer = connection.getresponse()
        if answer.status != 200:
            raise ModelError(_message(answer.read(65536), answer.status))
        while line := answer.readline():
            yield line.decode("utf-8", "replace").rstrip("\r\n")
    except ModelError:
        raise
    except (OSError, http.client.HTTPException) as error:
        if stop is not None and stop.asked:
            return
        if isinstance(error, TimeoutError):
            raise ModelError(f"{base} did not answer in time") from None
        if isinstance(error, ConnectionRefusedError):
            raise ModelError(f"nothing answers at {base}: is the server running?") from None
        raise ModelError(f"{base}: {error or type(error).__name__}") from None
    finally:
        if stop is not None:
            stop.hold(None)
        connection.close()


def _json(base: str, path: str, headers: dict[str, str] | None = None, timeout: float = 8) -> Any:
    try:
        return json.loads("\n".join(_lines(base, path, None, headers, timeout)))
    except ValueError:
        raise ModelError(f"{base} does not answer like a model server") from None


def _bearer(key: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


def models(use: dict[str, Any]) -> list[dict[str, Any]]:
    """The models that the chosen server has: name, whether it is loaded, and its context if the server says so."""
    provider = use["provider"]
    if provider == "claude":
        return [{"id": m} for m in CLAUDE_MODELS]
    if provider == "ollama":
        return [{"id": m["name"]} for m in _json(use["ollama_url"], "/api/tags").get("models", [])]
    if provider != "network":
        return []
    base, headers = use["net_url"], _bearer(use.get("net_key"))
    try:                                                 # LM Studio says more here than the common interface does
        rows = _json(base, "/api/v0/models", headers)["data"]
        return [{"id": m["id"], "loaded": m.get("state") == "loaded", "context": m.get("loaded_context_length"), "most": m.get("max_context_length"),
                 "tools": "tool_use" in (m.get("capabilities") or [])} for m in rows if m.get("type", "llm") in ("llm", "vlm")]
    except (ModelError, KeyError, TypeError, AttributeError):
        pass
    return [{"id": m["id"], **({"context": m["meta"]["n_ctx"]} if (m.get("meta") or {}).get("n_ctx") else {})} for m in _json(base, "/v1/models", headers).get("data", [])]


def nearby() -> list[str]:
    """The model servers that answer on this computer: LM Studio at the port it is set to, or one at a usual port."""
    ports = [1234, 1235, 8080, 8000]
    try:
        ports.insert(0, int(json.loads((Path.home() / ".lmstudio" / ".internal" / "http-server-config.json").read_text(encoding="utf-8"))["port"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    found = []
    for port in dict.fromkeys(ports):
        base = f"http://127.0.0.1:{port}"
        try:
            if isinstance(_json(base, "/v1/models", timeout=1.5).get("data"), list):
                found.append(base)
        except (ModelError, AttributeError):
            continue
    return found


def pick(rows: list[dict[str, Any]]) -> str:
    """The model to take when none is chosen: one that is loaded, else a Qwen3.8, else one that can use tools."""
    for fits in (lambda m: m.get("loaded"), lambda m: "qwen3.8" in m["id"].lower(), lambda m: m.get("tools"), lambda m: True):
        found = next((m["id"] for m in rows if fits(m)), "")
        if found:
            return found
    return ""


# tool calls -----------------------------------------------------------------------------------------------------------
def calls_in_text(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Tool calls that a server left in the text, in the two ways Qwen models write them: (the text without them, the calls)."""
    calls = []

    def take(match: re.Match[str]) -> str:
        inside = match.group(1).strip()
        named = re.match(r"<function=([\w.-]+)>(.*?)(?:</function>|\Z)", inside, re.S)
        if named:
            given: dict[str, Any] = {}
            for key, value in re.findall(r"<parameter=([\w.-]+)>\n?(.*?)\n?</parameter>", named.group(2), re.S):
                given[key] = value                       # the tools turn text into numbers and objects themselves
            calls.append({"id": f"call_{uuid.uuid4().hex[:10]}", "name": named.group(1), "arguments": json.dumps(given)})
            return ""
        try:
            item = json.loads(inside)
            given = item.get("arguments", {})
            calls.append({"id": f"call_{uuid.uuid4().hex[:10]}", "name": str(item["name"]), "arguments": given if isinstance(given, str) else json.dumps(given)})
            return ""
        except (ValueError, KeyError, AttributeError, TypeError):
            return match.group(0)
    rest = re.sub(r"<tool_call>(.*?)(?:</tool_call>|\Z)", take, text, flags=re.S)
    return rest.strip() if calls else text, calls


class _Thoughts:
    """Splits text that comes in pieces at ``<think>`` and ``</think>``: what the model thinks is shown apart from its answer."""

    def __init__(self, tell: Callable[[str, str], None]) -> None:
        self.tell, self.inside, self.rest, self.text = tell, False, "", ""

    def add(self, piece: str, end: bool = False) -> None:
        self.rest += piece
        while self.rest:
            mark = "</think>" if self.inside else "<think>"
            at = self.rest.find(mark)
            if at >= 0:
                self._say(self.rest[:at])
                self.rest, self.inside = self.rest[at + len(mark):], not self.inside
                continue
            keep = 0 if end else next((k for k in range(min(len(mark) - 1, len(self.rest)), 0, -1) if self.rest.endswith(mark[:k])), 0)
            self._say(self.rest[:len(self.rest) - keep])
            self.rest = self.rest[len(self.rest) - keep:]
            return

    def _say(self, piece: str) -> None:
        if piece:
            if not self.inside:
                self.text += piece
            self.tell("thinking" if self.inside else "text", piece)


# one answer -----------------------------------------------------------------------------------------------------------
def chat(use: dict[str, Any], messages: list[dict[str, Any]], tools: list[dict[str, Any]], tell: Callable[[str, str], None] = lambda kind, piece: None,
         stop: Stop | None = None, most: int = 8192) -> dict[str, Any]:
    """One answer: ``{text, calls: [{id, name, arguments}], cut, tokens, raw?}``.

    ``use`` are the settings; ``brief`` in them asks a local model to answer without thinking first.
    ``messages`` are ``{role: system|user|assistant|tool, text, calls?, id?, raw?}``; ``tools`` are ``{name, description, schema}``."""
    provider = use["provider"]
    if provider == "claude":
        return _claude(use, messages, tools, tell, stop, most)
    if provider == "ollama":
        return _ollama(use, messages, tools, tell, stop, most)
    if provider in ("network", "llamacpp"):
        return _openai(use, messages, tools, tell, stop, most)
    raise ModelError("no model is chosen: Settings › AI assistant")


def _finish(text: str, calls: list[dict[str, Any]], cut: bool, tokens: int | None, stop: Stop | None, **more: Any) -> dict[str, Any]:
    if not calls:
        text, calls = calls_in_text(text)
    if stop is not None and stop.asked:
        calls = []                                       # half a call must not be done
    return {"text": text.strip(), "calls": calls, "cut": cut, "tokens": tokens, **more}


def _openai(use: dict[str, Any], messages: list[dict[str, Any]], tools: list[dict[str, Any]], tell: Callable, stop: Stop | None, most: int) -> dict[str, Any]:
    out = []
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["id"], "content": m["text"]})
        elif m.get("calls"):
            out.append({"role": "assistant", "content": m["text"] or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in m["calls"]]})
        else:
            out.append({"role": m["role"], "content": m["text"]})
    base = use["net_url"] if use["provider"] == "network" else f"http://127.0.0.1:{use['llama_port']}"
    model = (use["net_model"] or pick(models(use))) if use["provider"] == "network" else "local"
    body = {"model": model, "messages": out, "stream": True, "stream_options": {"include_usage": True}, "max_tokens": most, "temperature": use["temperature"],
            **({"chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none"} if use.get("brief") else {}),   # llama.cpp and vLLM; LM Studio
            **({"tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools]} if tools else {})}
    thoughts, parts, cut, tokens, ended = _Thoughts(tell), {}, False, None, False
    for line in _lines(base, "/v1/chat/completions", body, _bearer(use.get("net_key") if use["provider"] == "network" else None), stop=stop):
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            ended = True
            break
        try:
            piece = json.loads(data)
        except ValueError:
            continue
        if piece.get("error"):
            raise ModelError(_message(data.encode(), 500))
        tokens = (piece.get("usage") or {}).get("total_tokens") or tokens
        for choice in piece.get("choices") or []:
            delta = choice.get("delta") or {}
            thought = delta.get("reasoning_content") or delta.get("reasoning")
            if thought:
                tell("thinking", thought)
            if delta.get("content"):
                thoughts.add(delta["content"])
            for call in delta.get("tool_calls") or []:
                held = parts.setdefault(call.get("index", len(parts)), {"id": "", "name": "", "arguments": ""})
                held["id"] = call.get("id") or held["id"]
                function = call.get("function") or {}
                held["name"] += function.get("name") or ""
                held["arguments"] += function.get("arguments") or ""
            if choice.get("finish_reason"):
                ended, cut = True, choice["finish_reason"] == "length"
    if not ended and not (stop is not None and stop.asked):
        raise ModelError("the answer broke off: the server closed the connection")
    thoughts.add("", end=True)
    calls = [{**c, "id": c["id"] or f"call_{uuid.uuid4().hex[:10]}"} for _, c in sorted(parts.items()) if c["name"]]
    return _finish(thoughts.text, calls, cut, tokens, stop)


def _ollama(use: dict[str, Any], messages: list[dict[str, Any]], tools: list[dict[str, Any]], tell: Callable, stop: Stop | None, most: int) -> dict[str, Any]:
    out, names = [], {}
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_name": names.get(m["id"], ""), "content": m["text"]})
            continue
        item: dict[str, Any] = {"role": m["role"], "content": m["text"]}
        if m.get("calls"):
            names.update({c["id"]: c["name"] for c in m["calls"]})
            item["tool_calls"] = [{"function": {"name": c["name"], "arguments": _object(c["arguments"])}} for c in m["calls"]]
        out.append(item)
    body = {"model": use["ollama_model"] or pick(models(use)), "messages": out, "stream": True, **({"think": False} if use.get("brief") else {}),
            "options": {"num_ctx": use["context"], "num_predict": most, "temperature": use["temperature"]},
            **({"tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools]} if tools else {})}
    thoughts, calls, cut, tokens, ended = _Thoughts(tell), [], False, None, False
    for line in _lines(use["ollama_url"], "/api/chat", body, stop=stop):
        if not line.strip():
            continue
        piece = json.loads(line)
        if piece.get("error"):
            raise ModelError(str(piece["error"])[:400])
        message = piece.get("message") or {}
        if message.get("thinking"):
            tell("thinking", message["thinking"])
        if message.get("content"):
            thoughts.add(message["content"])
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            calls.append({"id": f"call_{uuid.uuid4().hex[:10]}", "name": function.get("name", ""), "arguments": json.dumps(function.get("arguments") or {})})
        if piece.get("done"):
            ended, cut = True, piece.get("done_reason") == "length"
            tokens = (piece.get("prompt_eval_count") or 0) + (piece.get("eval_count") or 0) or None
    if not ended and not (stop is not None and stop.asked):
        raise ModelError("the answer broke off: the server closed the connection")
    thoughts.add("", end=True)
    return _finish(thoughts.text, calls, cut, tokens, stop)


def _object(text: str) -> dict[str, Any]:
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _claude(use: dict[str, Any], messages: list[dict[str, Any]], tools: list[dict[str, Any]], tell: Callable, stop: Stop | None, most: int) -> dict[str, Any]:
    key = use.get("claude_key") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ModelError("Claude needs an API key: Settings › AI assistant, or ANTHROPIC_API_KEY")
    system, out = "", []
    for m in messages:
        if m["role"] == "system":
            system = m["text"]
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["id"], "content": m["text"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)         # the results of one answer go back together
            else:
                out.append({"role": "user", "content": [block]})
        elif m["role"] == "assistant":                   # its own blocks, thinking and signatures too, exactly as they came
            blocks = m.get("raw") or [*([{"type": "text", "text": m["text"]}] if m["text"] else []),
                                      *({"type": "tool_use", "id": c["id"], "name": c["name"], "input": _object(c["arguments"])} for c in m.get("calls") or [])]
            if blocks:
                out.append({"role": "assistant", "content": blocks})
        else:
            out.append({"role": "user", "content": m["text"]})
    body = {"model": use["claude_model"], "max_tokens": max(most, 16000), "stream": True, "system": system, "messages": out,
            **({"tools": [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools]} if tools else {})}
    blocks: dict[int, dict[str, Any]] = {}
    typed: dict[int, str] = {}
    reason, tokens = None, 0
    for line in _lines(CLAUDE_URL, "/v1/messages", body, {"x-api-key": key, "anthropic-version": "2023-06-01"}, stop=stop):
        if not line.startswith("data:"):
            continue
        piece = json.loads(line[5:])
        kind, at = piece.get("type"), piece.get("index", 0)
        if kind == "error":
            raise ModelError(str((piece.get("error") or {}).get("message") or "the API reported an error")[:400])
        if kind == "message_start":
            used = piece["message"].get("usage") or {}
            tokens = sum(used.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        elif kind == "content_block_start":
            blocks[at], typed[at] = dict(piece["content_block"]), ""
        elif kind == "content_block_delta":
            delta = piece["delta"]
            for name, field, said in (("text_delta", "text", "text"), ("thinking_delta", "thinking", "thinking"), ("signature_delta", "signature", "")):
                if delta["type"] == name:
                    blocks[at][field] = (blocks[at].get(field) or "") + delta[field]
                    if said:
                        tell(said, delta[field])
            if delta["type"] == "input_json_delta":
                typed[at] += delta["partial_json"]
        elif kind == "content_block_stop" and blocks[at].get("type") == "tool_use":
            blocks[at]["input"] = _object(typed[at])
        elif kind == "message_delta":
            reason = piece["delta"].get("stop_reason") or reason
            tokens += (piece.get("usage") or {}).get("output_tokens") or 0
    stopped = stop is not None and stop.asked
    if reason is None and not stopped:
        raise ModelError("the answer broke off: the server closed the connection")
    raw = [blocks[k] for k in sorted(blocks)]
    text = "".join(b.get("text") or "" for b in raw if b["type"] == "text")
    if reason == "refusal":
        raise ModelError("Claude declined to answer this")
    calls = [{"id": b["id"], "name": b["name"], "arguments": json.dumps(b.get("input") or {})} for b in raw if b["type"] == "tool_use"]
    if stopped or reason == "max_tokens":                # no half tool call in what is sent back later
        calls, raw = [], []
    return {"text": text.strip(), "calls": calls, "cut": reason == "max_tokens", "tokens": tokens or None, "raw": raw}


def test(use: dict[str, Any]) -> dict[str, Any]:
    """Ask the chosen model to use a tool: that is what the assistant needs, not only that something answers."""
    began = time.monotonic()
    tools = [{"name": "add", "description": "Add two numbers.", "schema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}}, "required": ["a", "b"]}}]
    answer = chat(use, [{"role": "system", "text": "Use the tool for every calculation."}, {"role": "user", "text": "What is 17 + 25? Use the tool add."}], tools, most=2048)
    took = round(time.monotonic() - began, 1)
    notes = []
    if not any(c["name"] == "add" for c in answer["calls"]):
        notes.append("it answered, but it did not use the tool it was given: the assistant needs a model that can call tools")
    if use["provider"] == "network":
        rows = models(use)
        row = next((m for m in rows if m["id"] == (use["net_model"] or pick(rows))), {})
        if row.get("context") and row["context"] < 16384:
            notes.append(f"it is loaded with a context of only {row['context']} tokens: load it with 32768 or more")
    return {"seconds": took, "ok": not notes, "notes": notes}
