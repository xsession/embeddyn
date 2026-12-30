"""The Lab's tools for language models: the Workbench, its MCP server, the providers, and the assistant in the Lab."""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from embeddyn.agents import llama, llm
from embeddyn.agents.assistant import Assistant
from embeddyn.agents.workbench import SKILLS, TOOLS, Workbench

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("EMBEDDYN_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def ok(result):
    assert result["ok"], result
    return result


@pytest.fixture
def loop(tmp_path):
    """A motor whose speed a PI controller holds, built with the tools."""
    w = Workbench()
    ok(w.call("project_new", {"path": str(tmp_path / "speed.yaml"), "duration_seconds": 1.0, "step_seconds": 0.0005}))
    ok(w.call("part_add", {"part": "motor_dc", "name": "motor"}))
    ok(w.call("part_add", {"part": "pi_controller", "name": "pi", "parameters": '{"kp": 0.01, "ki": "0.2"}'}))   # objects as text, as small models send them
    ok(w.call("part_add", {"part": "slider", "name": "target", "settings": {"maximum": 500, "value": 300, "unit": "rad/s"}}))
    ok(w.call("connect", {"source": "target.value", "target": "pi.target"}))
    ok(w.call("connect", {"source": "motor.speed", "target": "pi.measured", "delay_steps": 1}))
    ok(w.call("connect", {"source": "pi.command", "target": "motor.duty"}))
    ok(w.call("project_set", {"metrics": {"speed": {"type": "step_response", "signal": "motor.speed", "target": "target.value"}}}))
    return w


# the tools ------------------------------------------------------------------------------------------------------------
def test_a_loop_is_built_run_saved_and_opened_again(loop, tmp_path):
    assert ok(loop.call("project_check", {}))["ready_to_run"]
    run = ok(loop.call("run", {"signals": "motor.speed"}))
    assert run["status"] == "done" and run["metrics"]["speed.final_value"] == pytest.approx(300, abs=0.1)
    ok(loop.call("project_save", {}))
    again = Workbench()
    parts = ok(again.call("project_open", {"path": str(tmp_path / "speed.yaml")}))["parts"]
    assert any("motor.speed (delay_steps 1)" in text for text in parts["pi"]["inputs"])
    assert ok(again.call("run", {}))["metrics"]["speed.final_value"] == pytest.approx(300, abs=0.1)


def test_a_failed_call_changes_nothing_and_says_what_to_do(loop):
    before, changes = json.dumps(loop.graph), loop.changes
    for name, arguments, says in (
            ("connect", {"source": "motor.sped", "target": "pi.measured"}, "motor.speed|speed"),
            ("connect", {"source": "motor.speed", "target": "motor.current"}, "output"),
            ("part_add", {"part": "motor_dcc", "name": "m2"}, "motor_dc"),
            ("part_set", {"name": "pi", "parameters": {"kpp": 1}}, "kp"),
            ("part_add", {"part": "motor_dc"}, "missing argument: name"),
            ("prt_add", {}, "part_add"),
            ("run", "{broken", "JSON")):
        result = loop.call(name, arguments)
        assert not result["ok"] and re.search(says, result["error"]), result
    assert json.dumps(loop.graph) == before and loop.changes == changes


def test_undo_takes_back_one_edit(loop):
    ok(loop.call("part_remove", {"name": "motor"}))
    assert not loop.call("project_show", {"part": "motor"})["ok"]
    ok(loop.call("project_undo", {}))
    assert ok(loop.call("project_show", {"part": "motor"}))["inputs"][0] == "duty <- pi.command"


def test_a_run_can_try_parameters_without_changing_the_project(loop):
    before = json.dumps(loop.graph, sort_keys=True, default=str)
    usual = ok(loop.call("run", {"signals": ["pi.command"]}))
    tried = ok(loop.call("run", {"parameters": {"pi": {"kp": 0.0, "ki": 0.05}}, "signals": ["pi.command"]}))
    assert tried["only_for_this_run"]["pi.ki"] == {"tried": 0.05, "in_the_project": 0.2} and "only_for_this_run" not in usual
    assert tried["signals"] != usual["signals"] and json.dumps(loop.graph, sort_keys=True, default=str) == before
    for wrong, word in (({"pi": {"kq": 1}}, "kq"), ({"pj": {"kp": 1}}, "pj"), ({"pi": 3}, "part by part")):
        refused = loop.call("run", {"parameters": wrong})
        assert not refused["ok"] and word in refused["error"]
    assert json.dumps(loop.graph, sort_keys=True, default=str) == before


def test_an_own_model_is_recorded(tmp_path):
    skill = (SKILLS / "python-plant" / "SKILL.md").read_text(encoding="utf-8")
    (tmp_path / "tank.py").write_text(re.search(r"```python\n(.*?)```", skill, re.S).group(1), encoding="utf-8")      # the skill's own example
    w = Workbench()
    ok(w.call("project_new", {"path": str(tmp_path / "t.yaml"), "duration_seconds": 300, "step_seconds": 0.05}))
    ok(w.call("part_add", {"model": "tank.py:Tank", "name": "tank", "parameters": {"area": 0.4}}))
    ok(w.call("part_add", {"part": "slider", "name": "valve", "settings": {"maximum": 0.05, "value": 0.01}}))
    ok(w.call("connect", {"source": "valve.value", "target": "tank.inflow"}))
    assert "last 0.25" in ok(w.call("run", {}))["signals"]["tank.level [m]"]


def test_a_board_without_firmware_is_not_ready(tmp_path):
    w = Workbench()
    ok(w.call("project_new", {"path": str(tmp_path / "u.yaml")}))
    ok(w.call("part_add", {"part": "devboard_arduino_uno", "name": "uno"}))
    checked = ok(w.call("project_check", {}))
    assert not checked["ready_to_run"] and "no firmware" in checked["errors"][0]


def test_the_shipped_examples_are_not_written_over():
    w = Workbench()
    ok(w.call("project_open", {"path": "dc-motor-speed-control"}))
    assert "example" in w.call("project_save", {})["error"]


def test_inside_the_lab_no_file_tool_is_offered():
    names = set(Workbench(hosted=True).tools())
    assert not names & {"project_open", "project_new", "project_save", "project_list"} and {"run", "connect", "part_add"} <= names


def test_skills_name_only_tools_and_skills_that_exist():
    names = {p.parent.name for p in SKILLS.glob("*/SKILL.md")}
    assert names == set(Workbench().call("skill", {})["skills"]) and len(names) == 8
    for file in SKILLS.glob("*/SKILL.md"):
        text = file.read_text(encoding="utf-8")
        assert text.startswith(f"---\nname: {file.parent.name}\n") and len(text) < 9000
        for used in re.findall(r"^(\w+) +\{\"", text, re.M):
            assert used in TOOLS, (file, used)


# the MCP server -------------------------------------------------------------------------------------------------------
def mcp(*lines, **env):
    said = subprocess.run([sys.executable, "-m", "embeddyn.agents.lab"], input="\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n", text=True,
                          capture_output=True, cwd=ROOT, env={**os.environ, **env}, timeout=120)
    return [json.loads(line) for line in said.stdout.splitlines()]


def test_the_mcp_server_speaks_only_json_even_when_a_simulator_prints():
    answers = mcp({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"jsonrpc": "2.0", "method": "notifications/initialized"}, "nonsense",
                  {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "control-loop"}},
                  {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "project_open", "arguments": {"path": "dc-motor-speed-control"}}},
                  {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "run", "arguments": {"duration_seconds": 0.01}}},
                  {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "nothing", "arguments": {}}}, {"jsonrpc": "2.0", "id": 7, "method": "what"})
    by = {a["id"]: a for a in answers}
    assert by[1]["result"]["serverInfo"]["name"] == "embeddyn-lab" and by[None]["error"]["code"] == -32700
    assert len(by[2]["result"]["tools"]) == len(TOOLS)
    assert "delay_steps" in by[3]["result"]["messages"][0]["content"]["text"]
    assert json.loads(by[5]["result"]["content"][0]["text"])["status"] == "done"
    assert by[6]["result"]["isError"] and by[7]["error"]["code"] == -32601


def install(kind, home):
    return subprocess.run([sys.executable, "-m", "embeddyn.agents.lab", "--install", kind, "--home", str(home)], text=True, capture_output=True, cwd=ROOT, timeout=60)


def test_installing_into_hermes_keeps_what_is_there(tmp_path):
    yaml = pytest.importorskip("yaml")
    config = tmp_path / "config.yaml"
    config.write_text("# mine\nmodel:\n  default: some-model   # keep\nmcp_servers:\n  other:\n    command: x\n", encoding="utf-8")
    for _ in range(2):                                    # a second time changes nothing more
        done = install("hermes", tmp_path)
        assert done.returncode == 0, done.stderr
    text = config.read_text(encoding="utf-8")
    held = yaml.safe_load(text)
    assert "# mine" in text and "# keep" in text and held["model"]["default"] == "some-model"
    assert set(held["mcp_servers"]) == {"other", "embeddyn_lab"} and Path(held["mcp_servers"]["embeddyn_lab"]["command"]).is_file()
    assert (tmp_path / "skills" / "embeddyn-lab" / "start-here" / "SKILL.md").is_file()


def test_installing_into_lm_studio_keeps_what_is_there(tmp_path):
    (tmp_path / "mcp.json").write_text('{"mcpServers": {"other": {"command": "x"}}}', encoding="utf-8")
    assert install("lmstudio", tmp_path).returncode == 0
    held = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert set(held) == {"other", "embeddyn-lab"}
    (tmp_path / "mcp.json").write_text("{broken", encoding="utf-8")
    assert install("lmstudio", tmp_path).returncode != 0 and (tmp_path / "mcp.json").read_text(encoding="utf-8") == "{broken"


# the settings ---------------------------------------------------------------------------------------------------------
def test_a_key_is_kept_for_the_owner_and_never_shown():
    shown = llm.save({"provider": "claude", "claude_key": " sk-test-123 ", "net_url": "http://localhost:1235/v1/"})
    assert shown["claude_key_saved"] and shown["net_url"] == "http://localhost:1235" and "sk-test-123" not in json.dumps(shown)
    if os.name != "nt":
        assert stat.S_IMODE(llm.settings_file().stat().st_mode) == 0o600
    llm.save({"claude_key": ""})
    assert llm.stored()["claude_key"] == "sk-test-123"
    assert not llm.save({"claude_key": None})["claude_key_saved"]


@pytest.mark.parametrize("values", [{"provider": "x"}, {"net_url": "file:///etc/passwd"}, {"net_url": "http://a:b@c"}, {"context": 10}, {"unknown": 1}, {"llama_binary": "relative/path"}, {"net_key": "two words"}])
def test_wrong_settings_are_refused(values):
    with pytest.raises(ValueError):
        llm.save(values)


# a model that follows a script ------------------------------------------------------------------------------------------
class Script:
    """A model server whose answers are given: a text, or a list of (tool, arguments). It speaks like OpenAI, Ollama and Anthropic."""

    def __init__(self, *answers):
        self.answers, self.asked, self.headers, self.slow = list(answers), [], [], 0.0
        script = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                rows = {"/api/v0/models": {"data": [{"id": "qwen3.8-27b", "type": "llm", "state": "loaded", "loaded_context_length": 32768, "capabilities": ["tool_use"]}]},
                        "/v1/models": {"data": [{"id": "qwen3.8-27b"}]},
                        "/api/tags": {"models": [{"name": "qwen3.8"}]}}.get(self.path)
                self.send_response(200 if rows else 404)
                self.end_headers()
                self.wfile.write(json.dumps(rows or {}).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                script.asked.append(body)
                script.headers.append(dict(self.headers))
                answer = script.answers.pop(0) if script.answers else "done"
                if isinstance(answer, int):
                    self.send_response(answer)
                    self.end_headers()
                    self.wfile.write(b'{"error": {"message": "out of memory"}}')
                    return
                self.send_response(200)
                self.end_headers()
                try:
                    for line in {"/v1/chat/completions": script.openai, "/api/chat": script.ollama, "/v1/messages": script.claude}[self.path](answer):
                        self.wfile.write(line.encode() + b"\n")
                        self.wfile.flush()
                        time.sleep(script.slow)
                except OSError:
                    pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    @staticmethod
    def openai(answer):
        def piece(delta, reason=None):
            return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": reason}]})
        yield piece({"reasoning_content": "hm"})
        if answer is None:                                          # it thinks until the answer is full
            yield piece({}, "length")
        elif isinstance(answer, str):
            for part in re.findall(r".{1,7}", answer, re.S):
                yield piece({"content": part})
            yield piece({}, "stop")
        else:
            for k, (name, arguments) in enumerate(answer):
                text = arguments if isinstance(arguments, str) else json.dumps(arguments)
                yield piece({"tool_calls": [{"index": k, "id": f"c{k}", "function": {"name": name, "arguments": ""}}]})
                for part in re.findall(r".{1,9}", text, re.S):
                    yield piece({"tool_calls": [{"index": k, "function": {"arguments": part}}]})
            yield piece({}, "tool_calls")
        yield "data: " + json.dumps({"choices": [], "usage": {"total_tokens": 1234}})
        yield "data: [DONE]"

    @staticmethod
    def ollama(answer):
        message = {"content": answer} if isinstance(answer, str) else {"content": "", "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in answer]}
        yield json.dumps({"message": {"thinking": "hm"}, "done": False})
        yield json.dumps({"message": message, "done": False})
        yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 1000, "eval_count": 234})

    @staticmethod
    def claude(answer):
        def event(kind, **more):
            return "data: " + json.dumps({"type": kind, **more})
        yield event("message_start", message={"usage": {"input_tokens": 1200}})
        yield event("content_block_start", index=0, content_block={"type": "thinking", "thinking": "", "signature": ""})
        yield event("content_block_delta", index=0, delta={"type": "thinking_delta", "thinking": "hm"})
        yield event("content_block_delta", index=0, delta={"type": "signature_delta", "signature": "SIG"})
        yield event("content_block_stop", index=0)
        if isinstance(answer, str):
            yield event("content_block_start", index=1, content_block={"type": "text", "text": ""})
            yield event("content_block_delta", index=1, delta={"type": "text_delta", "text": answer})
            yield event("content_block_stop", index=1)
        else:
            for k, (name, arguments) in enumerate(answer, 1):
                yield event("content_block_start", index=k, content_block={"type": "tool_use", "id": f"t{k}", "name": name, "input": {}})
                yield event("content_block_delta", index=k, delta={"type": "input_json_delta", "partial_json": json.dumps(arguments)})
                yield event("content_block_stop", index=k)
        yield event("message_delta", delta={"stop_reason": "end_turn" if isinstance(answer, str) else "tool_use"}, usage={"output_tokens": 34})


def use(script, monkeypatch, provider="network", **more):
    monkeypatch.setattr(llm, "CLAUDE_URL", script.url)
    llm.save({"provider": provider, "net_url": script.url, "ollama_url": script.url, "claude_key": "k", "net_key": "n", **more})


def finish(assistant, seconds=60):
    until = time.monotonic() + seconds
    while assistant.working and time.monotonic() < until:
        time.sleep(0.02)
    assert not assistant.working
    return assistant.poll()


def test_a_server_on_this_computer_is_found_at_the_port_lm_studio_is_set_to(tmp_path, monkeypatch):
    script = Script()
    port = int(script.url.rsplit(":", 1)[1])
    config = tmp_path / ".lmstudio" / ".internal" / "http-server-config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"port": port}), encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert llm.nearby()[0] == f"http://127.0.0.1:{port}"
    config.write_text("[]", encoding="utf-8")                      # a file it cannot use is no reason to fail
    assert f"http://127.0.0.1:{port}" not in llm.nearby()


@pytest.mark.parametrize("provider", ["network", "ollama", "claude"])
def test_the_assistant_edits_and_runs_with_every_provider(loop, monkeypatch, provider):
    script = Script([("part_set", {"name": "pi", "parameters": {"kp": 0.003}}), ("project_check", {})], [("run", {"signals": ["motor.speed"]})], "The speed settles at **300 rad/s**.")
    use(script, monkeypatch, provider)
    runs = []
    assistant = Assistant(launch=lambda session: runs.append(session.start()))
    assistant.ask("Make it softer", loop.graph)
    page = finish(assistant)
    kinds = [e["kind"] for e in page["entries"]]
    assert kinds == ["user", "assistant", "tool", "tool", "assistant", "tool", "run", "assistant"], page["entries"]
    assert all(e["state"] == "done" for e in page["entries"] if e["kind"] == "tool")
    assert page["entries"][-1]["text"].endswith("rad/s**.") and page["entries"][-1]["thinking"] == "hm" and page["tokens"] == 1234
    assert page["graph_version"] == 1 and next(n for n in page["graph"]["nodes"] if n["id"] == "pi")["spec"]["options"]["parameters"]["kp"] == 0.003
    assert "graph" not in assistant.poll(page["version"], page["graph_version"]) and runs[0].status == "done"
    last = script.asked[-1]
    assert "300" in json.dumps(last["messages"]) and last["tools"]
    if provider == "claude":
        assert last["messages"][1]["content"][0] == {"type": "thinking", "thinking": "hm", "signature": "SIG"}      # back exactly as it came
        assert [b["type"] for b in last["messages"][2]["content"]] == ["tool_result", "tool_result"] and "temperature" not in last
        assert script.headers[-1]["x-api-key"] == "k"
    if provider == "ollama":
        assert last["options"]["num_ctx"] == 32768


def test_calls_that_the_server_left_in_the_text_are_done(loop, monkeypatch):
    script = Script('<think>x</think><tool_call>\n{"name": "part_set", "arguments": {"name": "pi", "parameters": {"kp": 0.5}}}\n</tool_call>',
                    "<tool_call>\n<function=part_set>\n<parameter=name>\npi\n</parameter>\n<parameter=parameters>\n{\"ki\": 0.7}\n</parameter>\n</function>\n</tool_call>", "ok")
    use(script, monkeypatch)
    assistant = Assistant()
    assistant.ask("go", loop.graph)
    page = finish(assistant)
    held = next(n for n in page["graph"]["nodes"] if n["id"] == "pi")["spec"]["options"]["parameters"]
    assert (held["kp"], held["ki"]) == (0.5, 0.7) and "tool_call" not in json.dumps([e.get("text") for e in page["entries"] if e.get("state") == "done"])


def test_a_model_lost_in_thought_is_asked_once_more_to_act(loop, monkeypatch):
    script = Script(None, [("run", {})], "It settles.", None, None)
    use(script, monkeypatch)
    assistant = Assistant(launch=lambda session: session.start())
    assistant.ask("How fast is it?", loop.graph)
    said = finish(assistant)["entries"]
    assert said[-1]["text"] == "It settles." and [e["name"] for e in said if e["kind"] == "tool"] == ["run"]
    assert ["chat_template_kwargs" in body for body in script.asked] == [False, True, True]      # from the second try on, without thinking
    assert "thought too long" in script.asked[1]["messages"][-1]["content"]
    assistant.ask("And now?", loop.graph)
    said = finish(assistant)["entries"]
    assert said[-1]["kind"] == "problem" and "thought until" in said[-1]["text"] and len(script.asked) == 5


def test_the_same_call_again_and_again_is_stopped_and_broken_json_is_answered(loop, monkeypatch):
    script = Script([("run", "{broken")], *[[("part_info", {"id": "motor_dc"})]] * 9)
    use(script, monkeypatch)
    assistant = Assistant()
    assistant.ask("go", loop.graph)
    page = finish(assistant)
    assert page["entries"][-1]["kind"] == "problem" and "again and again" in page["entries"][-1]["text"] and len(script.asked) == 6
    first = script.asked[1]["messages"]
    assert first[-2]["tool_calls"][0]["function"]["arguments"] == "{}" and "not valid JSON" in first[-1]["content"]


def test_stop_ends_a_long_answer_and_the_next_question_works(loop, monkeypatch):
    script = Script("word " * 400, "short")
    script.slow = 0.02
    use(script, monkeypatch)
    assistant = Assistant()
    assistant.ask("go", loop.graph)
    until = time.monotonic() + 10
    while "word" not in json.dumps(assistant.poll()["entries"]) and time.monotonic() < until:
        time.sleep(0.02)
    began = time.monotonic()
    assistant.stop()
    assert finish(assistant, 5)["entries"][-1]["text"] == "Stopped." and time.monotonic() - began < 2
    assistant.ask("again", loop.graph)
    assert finish(assistant)["entries"][-1]["text"] == "short"


def test_errors_are_said_and_do_not_spoil_the_conversation(loop, monkeypatch):
    script = Script(500, "fine")
    use(script, monkeypatch)
    assistant = Assistant()
    assistant.ask("one", loop.graph)
    assert "out of memory" in finish(assistant)["entries"][-1]["text"]
    assistant.ask("two", loop.graph)
    finish(assistant)
    assert [m["role"] for m in script.asked[-1]["messages"]] == ["system", "user"]
    llm.save({"net_url": "http://127.0.0.1:9"})
    assistant.ask("three", loop.graph)
    assert "is the server running" in finish(assistant)["entries"][-1]["text"]
    llm.save({"provider": "off"})
    with pytest.raises(ValueError, match="no model"):
        assistant.ask("four", loop.graph)


def test_old_results_make_room(monkeypatch):
    assistant = Assistant()
    assistant._messages = [{"role": "user", "text": "a"}] + [{"role": "tool", "id": str(k), "text": "x" * 5000} for k in range(6)] + [{"role": "user", "text": "b" * 100}]
    assistant._fit(20000)
    assert [len(m["text"]) > 1000 for m in assistant._messages[1:7]] == [False, False, False, True, True, True]
    assistant._fit(5000)
    assert [m["text"][0] for m in assistant._messages] == ["b"]


# llama.cpp ------------------------------------------------------------------------------------------------------------
def test_the_models_folder_shows_models_only(tmp_path):
    for name in ("a/Qwen3.8.gguf", "a/mmproj-Qwen3.8.gguf", "b/big-00001-of-00002.gguf", "b/big-00002-of-00002.gguf", "readme.md"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    assert [m["name"] for m in llama.model_files({"models_dir": str(tmp_path)})] == ["a/Qwen3.8.gguf", "b/big-00001-of-00002.gguf"]


@pytest.mark.skipif(os.name == "nt", reason="a shell script stands for the program")
def test_the_server_is_started_watched_and_stopped(tmp_path):
    fake = tmp_path / "llama-server"                  # no HTTPServer: it asks for the name of the computer, which takes macOS half a minute
    fake.write_text(f"""#!{sys.executable}
import sys, http.server, socketserver
a = sys.argv
if '--broken' in a: print('error: unknown model architecture'); sys.exit(1)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self): self.send_response(200); self.end_headers()
    def log_message(self, *x): pass
print('args', ' '.join(a[1:]), flush=True)
socketserver.TCPServer.allow_reuse_address = True
socketserver.TCPServer(('127.0.0.1', int(a[a.index('--port') + 1])), H).serve_forever()
""", encoding="utf-8")
    fake.chmod(0o755)
    (tmp_path / "m.gguf").write_bytes(b"x")
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = {**llm.DEFAULTS, "llama_binary": str(fake), "models_dir": str(tmp_path), "llama_model": "m.gguf", "llama_port": port, "llama_gpu_layers": 99}
    server = llama.Server()
    try:
        server.ensure(settings, wait=20)
        pid = server.status()["pid"]
        assert server.status()["state"] == "ready" and "--jinja" in server.log[0] and "-ngl 99" in server.log[0]
        server.ensure(settings, wait=20)
        assert server.status()["pid"] == pid
        server.stop()
        assert server.status()["state"] == "stopped"
        with pytest.raises(llm.ModelError, match="unknown model architecture"):
            server.ensure({**settings, "llama_args": "--broken"}, wait=20)
    finally:
        server.stop()


def test_a_download_goes_on_and_is_checked(tmp_path, monkeypatch):
    import hashlib
    content = os.urandom(300_000)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            start = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(content) - start))
            self.end_headers()
            self.wfile.write(content[start:])
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url, target, job = f"http://127.0.0.1:{http.server_address[1]}/m.gguf", tmp_path / "m.gguf", {"label": "m"}
    (tmp_path / "m.gguf.part").write_bytes(content[:100_000])
    llama.Download().fetch(job, url, target, digest="sha256:" + hashlib.sha256(content).hexdigest())
    assert target.read_bytes() == content and job["got"] == 300_000
    with pytest.raises(RuntimeError, match="damaged"):
        llama.Download().fetch({"label": "x"}, url, tmp_path / "x.gguf", digest="sha256:00")
    http.shutdown()
    with pytest.raises(ValueError, match="https"):
        llama.get_model({"models_dir": str(tmp_path)}, "http://example.com/m.gguf")


def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    import tarfile
    import zipfile
    (tmp_path / "f").write_text("x")
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr("../out.txt", "x")
    with tarfile.open(tmp_path / "a.tar.gz", "w:gz") as t:
        t.add(tmp_path / "f", arcname="../out.txt")
    (tmp_path / "in").mkdir()
    for name in ("a.zip", "a.tar.gz"):
        with pytest.raises(Exception):
            llama.unpack(tmp_path / name, tmp_path / "in")
    assert not (tmp_path / "out.txt").exists()
