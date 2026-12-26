import io
import json
import subprocess
import urllib.error

import pytest

from bellproof import backends
from bellproof.backends import BackendError, Cached, ClaudeCLI, Ollama, Pause, child_env
from bellproof.checker import JUDGE_SCHEMA

from .fakes import FakeBackend, verdict


def claude_reply(reply, code=0):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return subprocess.CompletedProcess(command, code, json.dumps(reply), "")

    return ClaudeCLI(run=run), calls


def test_api_keys_never_reach_the_child():
    env = child_env({
        "ANTHROPIC_API_KEY": "x", "anthropic_auth_token": "x", "ANTHROPIC_BASE_URL": "x",
        "CLAUDE_CODE_USE_BEDROCK": "1", "PATH": "p",
    })
    assert env == {"PATH": "p"}


def test_claude_gets_no_tools_and_no_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    backend, calls = claude_reply({"is_error": False, "structured_output": verdict("opinion")})
    assert backend.ask("sys", "secret prompt", JUDGE_SCHEMA)["verdict"] == "opinion"
    command, options = calls[0]
    assert command[command.index("--tools") + 1] == ""
    for flag in ("--safe-mode", "--restricted", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in command
    assert "--bare" not in command
    assert "secret prompt" not in command and options["input"] == "secret prompt"
    assert "ANTHROPIC_API_KEY" not in options["env"]


def test_a_usage_limit_pauses():
    backend, _ = claude_reply({"is_error": True, "result": "You've hit your usage limit"}, code=1)
    with pytest.raises(Pause):
        backend.ask("s", "p", JUDGE_SCHEMA)


def test_other_errors_fail():
    backend, _ = claude_reply({"is_error": True, "result": "Not logged in"}, code=1)
    with pytest.raises(BackendError):
        backend.ask("s", "p", JUDGE_SCHEMA)


def test_a_wrong_shape_is_refused():
    with pytest.raises(BackendError):
        backends.parse_answer(verdict("proven"), JUDGE_SCHEMA)


def test_ollama_reads_the_answer():
    reply = {"message": {"content": json.dumps(verdict("not_found"))}}
    backend = Ollama(opener=lambda request, timeout: io.BytesIO(json.dumps(reply).encode()))
    assert backend.ask("s", "p", JUDGE_SCHEMA)["verdict"] == "not_found"


def test_a_crashed_model_says_so():
    def crash(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "x", {}, io.BytesIO(b"runner stopped"))

    with pytest.raises(BackendError, match="runner stopped"):
        Ollama(opener=crash).ask("s", "p", JUDGE_SCHEMA)


def test_cloud_models_are_refused():
    with pytest.raises(BackendError):
        Ollama("glm-5:cloud")


def test_cache_and_batches(tmp_path):
    fake = FakeBackend(verdict("opinion"))
    cached = Cached(fake, tmp_path / "c.db", batch=1)
    cached.ask("s", "one", JUDGE_SCHEMA)
    cached.ask("s", "one", JUDGE_SCHEMA)  # remembered, costs nothing
    assert len(fake.prompts) == 1
    with pytest.raises(Pause):
        cached.ask("s", "two", JUDGE_SCHEMA)
    cached.close()
