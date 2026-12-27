"""MCP server over stdio for embeddyn projects (JSON-RPC 2.0, one message per line), standard library only.

``python -m embeddyn.agents.lab`` serves the tools of :mod:`embeddyn.agents.workbench`; the skills are offered as prompts and
through the ``skill`` tool, for clients that know nothing of skills. ``--config`` prints what a client needs,
``--install`` writes it into LM Studio's or Hermes Agent's own settings (a copy of the old file stays beside it).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, TextIO

from ..workbench import SKILLS, Workbench

PROTOCOL_VERSION = "2025-06-18"
VERSIONS = ("2024-11-05", "2025-03-26", PROTOCOL_VERSION)
SERVER = {"name": "embeddyn-lab", "version": "1.0.0"}
MAX_RESULT = 12000                               # characters of one answer: small models are not to be flooded
REPO = Path(__file__).resolve().parents[3]
INSTRUCTIONS = ("Build, simulate and read embeddyn projects: firmware, electronics and mechanics together. Start with `skill` (no arguments) and read the skill "
                "that fits the task. Then project_open or project_new; find parts with part_search and part_info, never guess ids or pins; project_check before run. "
                "Nothing is written until project_save. Every answer has ok=true or ok=false with an error that says what to do.")


def render(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + f"\n... [{len(text) - MAX_RESULT} more characters cut: ask for one part, some signals or one section]"


class Server:
    def __init__(self, bench: Workbench | None = None) -> None:
        self.bench = bench or Workbench()

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return self._error(None, -32600, "a message is one JSON object")
        method, id_, params = message.get("method"), message.get("id"), message.get("params") or {}
        if "id" not in message:                       # a notification gets no answer
            return None
        if method == "initialize":
            wanted = params.get("protocolVersion")
            return self._result(id_, {"protocolVersion": wanted if wanted in VERSIONS else PROTOCOL_VERSION, "serverInfo": SERVER, "instructions": INSTRUCTIONS,
                                      "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}})
        if method == "ping":
            return self._result(id_, {})
        if method == "tools/list":
            return self._result(id_, {"tools": [{"name": n, "description": t["description"], "inputSchema": t["schema"]} for n, t in self.bench.tools().items()]})
        if method == "tools/call":
            value = self.bench.call(str(params.get("name") or ""), params.get("arguments"))
            return self._result(id_, {"content": [{"type": "text", "text": render(value)}], "isError": not value["ok"]})
        if method == "prompts/list":
            return self._result(id_, {"prompts": [{"name": n, "description": about} for n, about in self.bench.skill()["skills"].items()]})
        if method == "prompts/get":
            found = self.bench.call("skill", {"name": params.get("name") or "-"})
            if not found["ok"]:
                return self._error(id_, -32602, found["error"])
            return self._result(id_, {"messages": [{"role": "user", "content": {"type": "text", "text": found["text"]}}]})
        return self._error(id_, -32601, f"method not found: {method}")

    @staticmethod
    def _result(id_: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": id_, "result": result}

    @staticmethod
    def _error(id_: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _own_output() -> TextIO:
    """The protocol gets the real standard output to itself; what simulators print (also from C) goes to the error output."""
    sys.stdout.flush()
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return out


def serve() -> None:
    try:
        from ...mechatronics.gui import labsettings
        labsettings.apply()                           # Renode, ngspice and folders as the Lab's settings have them
    except Exception as error:                        # noqa: BLE001 - the tools that need none of it still work
        print(f"[embeddyn-lab] settings: {error}", file=sys.stderr)
    out, server = _own_output(), Server()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = server.handle(json.loads(line))
        except json.JSONDecodeError as error:
            reply = server._error(None, -32700, f"parse error: {error}")
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False) + "\n")
            out.flush()


# setting up a client --------------------------------------------------------------------------------------------------
def entry() -> dict[str, Any]:
    """How a client starts this server."""
    env = {"PYTHONPATH": str(REPO)}
    env.update({k: os.environ[k] for k in ("RENODE_BIN", "DOTNET_ROOT", "NGSPICE_HOME", "EMBEDDYN_HOME", "EMBEDDYN_RUNS_DIR") if os.environ.get(k)})
    return {"command": sys.executable, "args": ["-m", "embeddyn.agents.lab"], "env": env}


def _keep(file: Path) -> str:
    if not file.exists():
        return ""
    copy = file.with_name(f"{file.name}.bak-{time.strftime('%Y%m%d%H%M%S')}")
    shutil.copy2(file, copy)
    return str(copy)


def _write(file: Path, text: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + ".part")
    part.write_text(text, encoding="utf-8")
    if file.exists():
        shutil.copymode(file, part)
    os.replace(part, file)


def install_lmstudio(file: Path | None = None) -> dict[str, Any]:
    """LM Studio's ``mcp.json``; the other servers in it stay."""
    file = file or Path.home() / ".lmstudio" / "mcp.json"
    file = file / "mcp.json" if file.is_dir() else file
    held = json.loads(file.read_text(encoding="utf-8") or "{}") if file.exists() else {}
    if not isinstance(held, dict) or not isinstance(held.get("mcpServers", {}), dict):
        raise SystemExit(f"{file} is not what LM Studio writes: nothing was changed")
    copy = _keep(file)
    held.setdefault("mcpServers", {})[SERVER["name"]] = entry()
    _write(file, json.dumps(held, indent=2) + "\n")
    return {"written": str(file), "copy_of_the_old_one": copy}


def hermes_block() -> str:
    """The lines for Hermes Agent's config.yaml. JSON strings are YAML strings, so paths need no other care."""
    e, q = entry(), json.dumps
    return "\n".join(["mcp_servers:", "  embeddyn_lab:", f"    command: {q(e['command'])}", f"    args: {q(e['args'])}", "    timeout: 900", "    connect_timeout: 60",
                      "    env:", *(f"      {k}: {q(v)}" for k, v in e["env"].items())]) + "\n"


def install_hermes(home: Path | None = None) -> dict[str, Any]:
    """The server into Hermes Agent's ``config.yaml`` (its comments stay) and the skills into its ``skills`` folder."""
    import yaml
    home = home or Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    if not home.is_dir():
        raise SystemExit(f"there is no Hermes folder {home}: give it with --home")
    file = home / "config.yaml"
    text = file.read_text(encoding="utf-8") if file.exists() else ""
    held = yaml.safe_load(text) or {}
    servers = held.get("mcp_servers")
    copy = ""
    if servers and "embeddyn_lab" in servers:
        said = "the server is in config.yaml already"
    elif "mcp_servers" in held:                       # under the key that is there, so that the comments of the file stay
        lines = text.splitlines(keepends=True)
        k = next((i for i, line in enumerate(lines) if line.startswith("mcp_servers:")), None)
        if k is None or not isinstance(servers, (dict, type(None))) or lines[k].split("#")[0].strip() not in ("mcp_servers:", "mcp_servers: {}"):
            raise SystemExit(f"mcp_servers in {file} is written in a way this cannot add to. Put this under it yourself:\n\n{hermes_block()}")
        indent = next((len(line) - len(line.lstrip()) for line in lines[k + 1:] if line.strip() and not line.lstrip().startswith("#")), 2) if servers else 2
        lines[k] = "mcp_servers:\n"
        block = hermes_block().splitlines()[1:]
        lines.insert(k + 1, "".join(" " * (indent - 2) + line + "\n" for line in block))
        text, said = "".join(lines), "the server was added"
    else:
        text, said = text.rstrip("\n") + ("\n\n" if text.strip() else "") + hermes_block(), "the server was added"
    after = yaml.safe_load(text)
    if {k: v for k, v in after.items() if k != "mcp_servers"} != {k: v for k, v in held.items() if k != "mcp_servers"} or "embeddyn_lab" not in after["mcp_servers"]:
        raise SystemExit(f"{file} could not be changed safely: nothing was written. Add this yourself:\n\n{hermes_block()}")
    if said == "the server was added":
        copy = _keep(file)
        _write(file, text)
    link, skills = home / "skills" / SKILLS.name, "linked"
    link.parent.mkdir(exist_ok=True)
    if link.is_symlink():
        link.unlink()
    if link.exists():
        skills = f"{link} exists and is no link: left as it is"
    else:
        try:
            link.symlink_to(SKILLS, target_is_directory=True)
        except OSError:                               # Windows without the right to make links
            shutil.copytree(SKILLS, link)
            skills = "copied"
    return {"written": str(file), "server": said, "skills": skills, "copy_of_the_old_one": copy}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m embeddyn.agents.lab", description="MCP server for embeddyn projects (stdio). Without options it serves.")
    parser.add_argument("--config", choices=("json", "hermes"), help="print what a client needs: mcp.json (LM Studio, Claude, others) or Hermes' config.yaml")
    parser.add_argument("--install", choices=("lmstudio", "hermes"), help="write it into that program's settings; a copy of the old file is kept")
    parser.add_argument("--home", type=Path, help="Hermes' folder, or the one with LM Studio's mcp.json, when it is not at the usual place")
    parser.add_argument("--tools", action="store_true", help="list the tools")
    given = parser.parse_args()
    if given.config:
        print(hermes_block() if given.config == "hermes" else json.dumps({"mcpServers": {SERVER["name"]: entry()}}, indent=2))
    elif given.install:
        print(json.dumps(install_hermes(given.home) if given.install == "hermes" else install_lmstudio(given.home), indent=2))
    elif given.tools:
        for name, item in Workbench().tools().items():
            print(f"{name}: {item['description']}")
    else:
        serve()
