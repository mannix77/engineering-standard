"""The transcript upload script, the session-start recorder and the developer setup script."""
import json
import os
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "template"
UPLOAD = TEMPLATE / "scripts" / "ai-attribution" / "upload-transcript.sh"
SETUP = TEMPLATE / "scripts" / "ai-attribution" / "setup.sh"
SESSION_START = TEMPLATE / ".claude" / "hooks" / "session_start.py"
FAKE_GH = """#!/usr/bin/env bash
# Stand-in for the GitHub CLI: records each call, and fails a PUT when asked to.
printf '%s\\n' "$*" >> "$GH_LOG"
while [ $# -gt 0 ]; do
  if [ "$1" = "--input" ]; then cp "$2" "$GH_LOG.payload"; fi
  if [ "$1" = "PUT" ] && [ -n "${GH_FAIL_PUT:-}" ]; then exit 1; fi
  shift
done
"""


def run(arguments, cwd, env, text=None):
    return subprocess.run(arguments, cwd=cwd, env=env, input=text, capture_output=True, text=True, timeout=30)


@pytest.fixture
def workspace(tmp_path):
    """A repository, a home folder whose name has a space and an apostrophe, and a stand-in `gh`.

    Returns (repository path, environment).
    """
    repo, home, tools, scratch = tmp_path / "repo", tmp_path / "home" / "o'connor family", tmp_path / "bin", tmp_path / "tmp"
    for folder in (repo, home, tools, scratch):
        folder.mkdir(parents=True)
    (tools / "gh").write_text(FAKE_GH)
    (tools / "gh").chmod(0o755)
    env = {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
           "TMPDIR": str(scratch), "GH_LOG": str(tmp_path / "gh.log")}
    run(["git", "init", "-q", str(repo)], repo, env)
    return repo, env


def transcript(workspace, text='{"role": "user"}\n'):
    target = workspace[0] / "session.jsonl"
    target.write_text(text)
    return target


def configure(workspace, **settings):
    repo, env = workspace
    for key, value in settings.items():
        run(["git", "config", f"ai.{key}", value], repo, env)


def upload(workspace, source, **extra):
    repo, env = workspace
    return run(["bash", str(UPLOAD), "session-1", str(source)], repo, {**env, **extra})


def scan(workspace, source):
    repo, env = workspace
    result = run(["bash", str(UPLOAD), "--scan", str(source)], repo, env)
    return result.returncode, "no secrets detected" in result.stdout


def gh_calls(workspace):
    return Path(workspace[1]["GH_LOG"]).read_text().splitlines()


def test_should_report_a_clean_transcript_as_clean(workspace):
    assert scan(workspace, transcript(workspace)) == (0, True)


def test_should_report_a_transcript_holding_a_token(workspace):
    token = "ghp_" + "a" * 36
    assert scan(workspace, transcript(workspace, f'{{"text": "{token}"}}\n')) == (1, False)


def test_should_not_report_a_file_as_clean_that_it_could_not_read(workspace):
    code, called_clean = scan(workspace, workspace[0] / "no-such-transcript.jsonl")
    assert (code not in (0, 1), called_clean) == (True, False)


def test_should_leave_no_copy_of_the_transcript_behind_when_the_upload_fails(workspace):
    configure(workspace, transcriptBackend="github", transcriptGithubRepo="someone/transcripts")
    result = upload(workspace, transcript(workspace), GH_FAIL_PUT="1")
    left_behind = list(Path(workspace[1]["TMPDIR"]).iterdir())
    assert (result.returncode != 0, left_behind) == (True, [])


def test_should_look_up_and_update_the_same_branch(workspace):
    configure(workspace, transcriptBackend="github", transcriptGithubRepo="someone/transcripts",
              transcriptGithubBranch="archive")
    upload(workspace, transcript(workspace))
    payload = json.loads(Path(workspace[1]["GH_LOG"] + ".payload").read_text())
    assert (gh_calls(workspace)[0].split()[1], payload["branch"]) == ("repos/someone/transcripts/git/trees/archive", "archive")


def test_should_use_main_for_both_when_no_branch_is_configured(workspace):
    configure(workspace, transcriptBackend="github", transcriptGithubRepo="someone/transcripts")
    upload(workspace, transcript(workspace))
    payload = json.loads(Path(workspace[1]["GH_LOG"] + ".payload").read_text())
    assert (gh_calls(workspace)[0].split()[1], payload["branch"]) == ("repos/someone/transcripts/git/trees/main", "main")


def recorded(workspace, session):
    """Run the session-start recorder; return what a shell reads back from the state it wrote."""
    repo, env = workspace
    run(["python3", str(SESSION_START)], repo, env, text=json.dumps(session))
    state = Path(env["HOME"]) / ".claude" / "ai-attribution" / f"{session['session_id']}.env"
    shown = run(["bash", "-c", '. "$1"; printf "%s|%s" "$AI_MODEL" "$TRANSCRIPT_PATH"', "bash", str(state)], repo, env)
    return shown.returncode, shown.stdout


def test_should_record_a_transcript_path_that_holds_an_apostrophe(workspace):
    session = {"session_id": "session-1", "model": "a-model", "transcript_path": "/home/o'connor/session 1.jsonl"}
    assert recorded(workspace, session) == (0, "a-model|/home/o'connor/session 1.jsonl")


def test_should_not_run_what_a_recorded_value_contains(workspace):
    session = {"session_id": "session-1", "model": "$(touch injected)", "transcript_path": "`touch injected`"}
    code, shown = recorded(workspace, session)
    assert (code, shown, (workspace[0] / "injected").exists()) == (0, "$(touch injected)|`touch injected`", False)


def test_should_register_a_recorder_that_runs_from_a_home_folder_with_a_space(workspace):
    repo, env = workspace
    (repo / ".claude" / "hooks").mkdir(parents=True)
    (repo / ".claude" / "hooks" / "session_start.py").write_text(SESSION_START.read_text())
    run(["bash", str(SETUP), "--global-hooks"], repo, env)
    settings = json.loads((Path(env["HOME"]) / ".claude" / "settings.json").read_text())
    command = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    ran = run(["sh", "-c", command], repo, env, text=json.dumps({"session_id": "session-2", "model": "a-model"}))
    state = Path(env["HOME"]) / ".claude" / "ai-attribution" / "session-2.env"
    assert (ran.returncode, state.exists()) == (0, True)
