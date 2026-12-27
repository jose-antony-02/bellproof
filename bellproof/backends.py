"""Two AI "brains" behind one door: ask(system, prompt, schema) -> dict."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

CACHE_FILE = Path("data") / "cache.db"
TIMEOUT_SECONDS = 600


class BackendError(Exception):
    """The AI could not give a usable answer."""


class ClaudeMissing(BackendError):
    """The `claude` program is not installed."""


class NotSignedIn(BackendError):
    """Claude Code is installed but nobody is signed in."""


class Pause(Exception):
    """Stop for now. Everything done so far is saved; run again later."""


def parse_answer(data, schema):
    """Make sure the answer has the shape we asked for."""
    if not isinstance(data, dict):
        raise BackendError(f"Answer is not an object: {data!r:.200}")
    for key in schema.get("required", []):
        if key not in data:
            raise BackendError(f"Answer is missing {key!r}")
        rule = schema["properties"][key]
        kind = {"string": str, "array": list}.get(rule.get("type"))
        if kind and not isinstance(data[key], kind):
            raise BackendError(f"Answer has the wrong type for {key!r}")
        if "enum" in rule and data[key] not in rule["enum"]:
            raise BackendError(f"Answer has an unknown {key!r}: {data[key]!r}")
    return data


def child_env(env):
    """A copy of the environment without anything that could bill an API account.

    Claude Code prefers ANTHROPIC_API_KEY over your subscription login, so it
    must not reach the child. We never read the values, we only drop them.
    """
    keep = {}
    for name, value in env.items():
        upper = name.upper()
        if upper.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_")):
            continue
        if upper in {"CLAUDECODE", "CLAUDE_CODE_SIMPLE"}:
            continue
        keep[name] = value
    return keep


def read_reply(done, schema):
    """What the `claude` program answered, or the right kind of error."""
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = None
    if done.returncode != 0 or not reply or reply.get("is_error"):
        said = str((reply or {}).get("result") or done.stderr or done.stdout)[:500]
        status = (reply or {}).get("api_error_status")
        if status == 429 or any(w in said.lower() for w in ("usage limit", "rate limit", "hit your", "limit reached")):
            raise Pause(f"Claude says you hit a limit: {said}")
        if status == 401 or any(w in said.lower() for w in ("not logged in", "/login", "oauth token")):
            raise NotSignedIn(f"Claude Code is not signed in: {said}")
        raise BackendError(f"Claude failed: {said}")
    return parse_answer(reply.get("structured_output"), schema)


class ClaudeCLI:
    """Your own Claude subscription, through the installed `claude` program.

    The text we send includes repo files, which could contain hidden
    instructions. So the model gets no tools at all, no settings, no plugins,
    and runs in an empty folder.
    """

    name = "claude"

    def __init__(self, model="haiku", run=subprocess.run):
        self.model = model
        self._run = run

    def command(self, system, schema):
        program = shutil.which("claude") or "claude"
        return [
            program, "-p",
            "--model", self.model,
            "--system-prompt", system,
            "--output-format", "json",
            "--json-schema", json.dumps(schema),
            "--tools", "",
            "--disallowedTools", "mcp__*",
            "--strict-mcp-config",
            "--safe-mode",
            "--restricted",
            "--disable-slash-commands",
            "--no-session-persistence",
        ]

    def ask(self, system, prompt, schema):
        with tempfile.TemporaryDirectory() as empty:
            try:
                done = self._run(
                    self.command(system, schema), input=prompt, cwd=empty,
                    env=child_env(os.environ), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=TIMEOUT_SECONDS,
                )
            except FileNotFoundError:
                raise ClaudeMissing("The `claude` program was not found. Install Claude Code.")
            except subprocess.TimeoutExpired:
                raise BackendError("Claude took too long to answer.")
        return read_reply(done, schema)


class Ollama:
    """A small model on your own computer. Free and private."""

    name = "ollama"
    URL = "http://127.0.0.1:11434/api/chat"

    def __init__(self, model="qwen3:4b", opener=urllib.request.urlopen):
        if "cloud" in model.lower():
            raise BackendError("Ollama ':cloud' models leave your computer. Pick a local one.")
        self.model = model
        self._open = opener

    def ask(self, system, prompt, schema):
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": schema,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": 8192},
        }
        request = urllib.request.Request(
            self.URL, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with self._open(request, timeout=TIMEOUT_SECONDS) as response:
                reply = json.loads(response.read())
            data = json.loads(reply["message"]["content"])
        except urllib.error.HTTPError as error:  # it answered, but the model failed
            said = error.read().decode(errors="replace")[:300]
            raise BackendError(
                f"Ollama's model failed (HTTP {error.code}): {said} "
                "Its server.log says why.")
        except (urllib.error.URLError, TimeoutError) as error:
            raise BackendError(f"Ollama is not answering ({error}). Is it running?")
        except (KeyError, ValueError) as error:
            raise BackendError(f"Ollama gave an unreadable answer: {error}")
        return parse_answer(data, schema)


class Cached:
    """Remember every answer, and stop after `batch` new ones."""

    def __init__(self, backend, path=CACHE_FILE, batch=None):
        self.backend = backend
        self.name, self.model = backend.name, backend.model
        self.batch = batch
        self.new_calls = 0
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()  # several checks may run side by side
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, value TEXT)")

    def ask(self, system, prompt, schema):
        key = hashlib.sha256(json.dumps(
            [self.name, self.model, system, prompt, schema], sort_keys=True,
        ).encode()).hexdigest()
        with self._lock:
            row = self._db.execute("SELECT value FROM answers WHERE key = ?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
            if self.batch is not None and self.new_calls >= self.batch:
                raise Pause(f"Batch of {self.batch} AI calls is done.")
            self.new_calls += 1
        answer = self.backend.ask(system, prompt, schema)
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO answers VALUES (?, ?)", (key, json.dumps(answer)))
        return answer

    def close(self):
        self._db.close()


def make_backend(name, model=None):
    kinds = {"claude": ClaudeCLI, "ollama": Ollama}
    return kinds[name](model) if model else kinds[name]()
