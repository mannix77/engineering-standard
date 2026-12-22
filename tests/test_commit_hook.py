"""The prepare-commit-msg hook: what it records about a commit made in an AI session."""
import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "template" / ".githooks" / "prepare-commit-msg"


@pytest.fixture
def clone(tmp_path):
    """An empty repository with a model id configured, and a home folder of its own."""
    repo, home = tmp_path / "repo", tmp_path / "home" / "a-person"
    repo.mkdir()
    home.mkdir(parents=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env, timeout=30)
    subprocess.run(["git", "-C", str(repo), "config", "ai.model", "a-model"], check=True, env=env, timeout=30)
    return repo, env


def stamped(clone, config=()):
    """Run the hook on a one-line message inside an AI session; return the AI-Transcript value."""
    repo, env = clone
    for key, value in config:
        subprocess.run(["git", "-C", str(repo), "config", key, value], check=True, env=env, timeout=30)
    message = repo / "MESSAGE"
    message.write_text("Change something\n")
    session = {**env, "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "session-1"}
    subprocess.run(["bash", str(HOOK), str(message)], check=True, cwd=repo, env=session, timeout=30)
    lines = [line for line in message.read_text().splitlines() if line.startswith("AI-Transcript:")]
    return lines[0].split(":", 1)[1].strip()


def test_should_not_record_the_authors_home_folder_in_a_commit(clone):
    assert stamped(clone) == "local-archive/session-1.jsonl"


def test_should_record_the_published_address_when_one_is_configured(clone):
    address = stamped(clone, [("ai.transcriptBaseUrl", "https://example.test/transcripts/")])
    assert address == "https://example.test/transcripts/session-1.jsonl"


def test_should_not_record_a_configured_archive_folder_either(clone):
    assert stamped(clone, [("ai.transcriptArchiveDir", "/somewhere/private")]) == "local-archive/session-1.jsonl"
