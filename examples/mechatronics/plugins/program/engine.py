"""Talks to a program over its standard input and output, one line for each question and answer:

    embeddyn writes                          the program answers
    start <input 1> <input 2> ...            <output 1> <output 2> ...      the values at time 0
    step <until, s> <input 1> <input 2> ...  <output 1> <output 2> ...      calculated up to that time
    stop                                     nothing: it ends

The program must write each answer at once (flush), and what else it has to say to its standard error.
"""
import os
import queue
import re
import shlex
import subprocess
import threading
from collections import deque

from embeddyn.mechatronics.adapters.engine import Engine
from embeddyn.services import system_python


def patience():
    return 20.0


def pins(text, what):
    """[(name, unit)] of "power [W], fan [rpm]"."""
    out = []
    for word in filter(None, (w.strip() for w in str(text).split(","))):
        match = re.fullmatch(r"([A-Za-z_]\w*)\s*(?:\[([^\]]*)\])?", word)
        if not match:
            raise ValueError(f"{what}: {word!r} must be a name, or a name with its unit as in: power [W]")
        out.append((match[1], match[2] or ""))
    if len({name for name, _ in out}) != len(out):
        raise ValueError(f"{what}: a name is there twice")
    return out


class Program(Engine):
    """A simulation program of your own, started for each run in the project's folder."""
    inputs = ("power",)
    outputs = ("temperature",)
    units = {"power": "W", "temperature": "degC"}

    @classmethod
    def port_names(cls, settings):
        return (tuple(name for name, _ in pins(settings.get("takes") or "power [W]", "takes")),
                tuple(name for name, _ in pins(settings.get("gives") or "temperature [degC]", "gives")))

    @classmethod
    def port_units(cls, settings):
        return dict(pins(settings.get("takes") or "power [W]", "takes") + pins(settings.get("gives") or "temperature [degC]", "gives"))

    def __init__(self, command: str = "", takes: str = "power [W]", gives: str = "temperature [degC]"):
        self.command = str(command)
        self.takes, self.gives = ([name for name, _ in pins(text, what)] for text, what in ((takes, "takes"), (gives, "gives")))
        self.process = None

    def start(self, values):
        words = shlex.split(self.command)
        if not words:
            raise ValueError("the simulation program has no command yet: enter one in its settings, e.g. python3 rod.py")
        beside = self.folder / words[0]
        if os.name == "nt" and not beside.is_file():       # "lag" is lag.exe there
            beside = beside.with_name(beside.name + ".exe")
            if words[0] in ("python", "python3"):
                words[0] = system_python(words[0])
        try:
            self.process = subprocess.Popen([str(beside.resolve()) if beside.is_file() else words[0], *words[1:]], cwd=self.folder, text=True, bufsize=1,
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            raise ValueError(f"the program {words[0]} does not start: {error}") from None
        self.answers, self.said = queue.Queue(), deque(maxlen=5)
        self.listeners = [threading.Thread(target=self._listen, args=(self.process.stdout, self.answers.put), daemon=True),
                          threading.Thread(target=self._listen, args=(self.process.stderr, self.said.append), daemon=True)]
        for listener in self.listeners:
            listener.start()
        self.now = self._ask("start", values)

    @staticmethod
    def _listen(stream, take):
        for line in stream:
            take(line.rstrip("\n"))
        take(None)

    def step(self, now, until, values):
        if until > now:                                    # the first step is at time 0
            self.now = self._ask(f"step {until!r}", values)
        return self.now

    def _ask(self, what, values):
        question = " ".join([what, *(repr(float(values[name])) if name in values else "0.0" for name in self.takes)])
        try:
            self.process.stdin.write(question + "\n")
            self.process.stdin.flush()
            answer = self.answers.get(timeout=patience())
        except OSError:                                    # it has ended: its last words say why
            answer = None
        except queue.Empty:
            raise TimeoutError(f"{self.command}: no answer to \"{question}\" in {patience():g} s. Does it flush its output?{self._words()}") from None
        if answer is None:
            self.listeners[1].join(1)
            raise RuntimeError(f"{self.command} ended by itself at \"{question}\"{self._words()}")
        try:
            numbers = [float(word) for word in answer.split()]
        except ValueError:
            numbers = []
        if len(numbers) != len(self.gives):
            raise ValueError(f"{self.command} answered \"{answer[:120]}\" to \"{question}\": {len(self.gives)} numbers are expected ({', '.join(self.gives)})")
        return dict(zip(self.gives, numbers))

    def _words(self):
        said = [line for line in self.said if line]
        return ". It said: " + " / ".join(said) if said else ""

    def stop(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.stdin.write("stop\n")
            process.stdin.close()
        except OSError:
            pass
        for end in (lambda: None, process.terminate, process.kill):
            end()
            try:
                process.wait(2)
                break
            except subprocess.TimeoutExpired:
                continue
        for listener in self.listeners:
            listener.join(1)
