"""Step definitions for tests/features/adopt.feature. Each scenario gets its own git repository."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pytest_bdd import given, scenarios, then, when

ROOT = Path(__file__).resolve().parents[1]
ADOPT = ROOT / "bin" / "adopt"
MANAGED_SCRIPT = "scripts/ai-attribution/check-commits.sh"
BLOCK_BEGIN = "<!-- engineering-standard:begin"

scenarios("features/adopt.feature")


def run(args, cwd, env=None, timeout=60):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def adopt(repo, *flags):
    return run([sys.executable, str(ADOPT), str(repo), *flags], cwd=repo)


def human_env():
    """An environment with no AI session and no user git configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "GIT_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_AUTHOR_NAME="Pat", GIT_AUTHOR_EMAIL="pat@example.com",
               GIT_COMMITTER_NAME="Pat", GIT_COMMITTER_EMAIL="pat@example.com")
    return env


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "project"
    path.mkdir()
    assert run(["git", "init", "-q", "-b", "main"], cwd=path).returncode == 0
    return path


@pytest.fixture
def outcome():
    return {}


# --- context ---------------------------------------------------------------

@given("a repository with no standard files")
def empty_repository(repo):
    assert not (repo / ".githooks").exists()


@given("a repository whose agent instructions describe the project")
def repository_with_instructions(repo):
    (repo / "CLAUDE.md").write_text("# Widget service\n\nBills customers for widgets.\n")


@given("a repository whose Claude settings grant a permission")
def repository_with_settings(repo):
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}}))


@given("a repository that has adopted the standard")
def adopted_repository(repo):
    assert adopt(repo).returncode == 0


@given("an adopted repository whose spec baseline the project has lowered")
def adopted_with_lowered_baseline(repo, outcome):
    assert adopt(repo).returncode == 0
    path = repo / "tools" / "bdd" / "baseline.json"
    baseline = json.loads(path.read_text())
    baseline["targets"]["tests"]["ignore"] = ["not-should"]  # a project decision the standard must not undo
    path.write_text(json.dumps(baseline, indent=2) + "\n")
    outcome["baseline"] = path.read_text()


@given("a repository with a test that asserts nothing")
def repository_with_weak_test(repo):
    (repo / "tests").mkdir()
    (repo / "tests" / "test_widget.py").write_text("def test_widget():\n    value = 1 + 1\n")


@given("an adopted repository where a managed script has been changed")
def adopted_with_edited_script(repo):
    assert adopt(repo).returncode == 0
    with open(repo / MANAGED_SCRIPT, "a") as handle:
        handle.write("\n# local tweak\n")


# --- action ----------------------------------------------------------------

@when("the owner adopts the standard")
def owner_adopts(repo, outcome):
    outcome["result"] = adopt(repo)
    assert outcome["result"].returncode == 0, outcome["result"].stderr


@when("the owner checks the repository against the standard")
def owner_checks(repo, outcome):
    outcome["result"] = adopt(repo, "--check")


@when("a change is committed outside an AI session")
def commit_by_hand(repo):
    (repo / "notes.txt").write_text("hello\n")
    env = human_env()
    assert run(["git", "add", "-A"], cwd=repo, env=env).returncode == 0  # with the adopted files: the hook needs VERSION
    committed = run(["git", "commit", "-q", "-m", "Add notes"], cwd=repo, env=env)
    assert committed.returncode == 0, committed.stderr


# --- outcome ---------------------------------------------------------------

@then("the standard's tooling is in use")
def tooling_installed(repo):
    expected = [
        ".githooks/prepare-commit-msg", ".githooks/pre-commit", MANAGED_SCRIPT,
        "scripts/ai-attribution/setup.sh", "scripts/ai-attribution/trailer-block.sh",
        "tools/bdd/bdd_lint.py", "tools/bdd/tdd_lint.py", "tools/bdd/check_specs.py",
        "tools/bdd/example_map.py", "tools/bdd/baseline.json", "tools/test_rules.py", "tools/version_check.py",
        ".github/workflows/ai-attribution.yml", ".github/workflows/ai-attribution-audit.yml",
        ".github/workflows/bdd-specs.yml", ".github/PULL_REQUEST_TEMPLATE.md",
        ".claude/hooks/session_start.py", ".claude/settings.json",
        "docs/AI_ATTRIBUTION.md", "docs/ENGINEERING_STANDARD.md", "CLAUDE.md", ".engineering-standard.json",
    ]
    missing = [name for name in expected if not (repo / name).is_file()]
    hooks_path = run(["git", "config", "--get", "core.hooksPath"], cwd=repo).stdout.strip()
    executable = os.access(repo / ".githooks" / "prepare-commit-msg", os.X_OK)
    assert (missing, hooks_path, executable) == ([], ".githooks", True)


@then("the project's description is followed by the standard's section")
def description_kept(repo):
    text = (repo / "CLAUDE.md").read_text()
    assert text.startswith("# Widget service\n\nBills customers for widgets.\n") and BLOCK_BEGIN in text


@then("the permission is kept alongside the attribution hooks")
def permission_kept(repo):
    settings = json.loads((repo / ".claude" / "settings.json").read_text())
    commands = [h["command"] for g in settings["hooks"]["SessionStart"] for h in g["hooks"]]
    assert (settings["permissions"], len(commands)) == ({"allow": ["Bash(ls:*)"]}, 1)


@then("the standard appears exactly once")
def standard_once(repo):
    settings = json.loads((repo / ".claude" / "settings.json").read_text())
    registered = {event: sum(len(g["hooks"]) for g in groups) for event, groups in settings["hooks"].items()}
    sections = (repo / "CLAUDE.md").read_text().count(BLOCK_BEGIN)
    assert (sections, registered) == (1, {"SessionStart": 1, "SessionEnd": 1, "PostToolUse": 1})


@then("the project's baseline is unchanged")
def baseline_unchanged(repo, outcome):
    assert (repo / "tools" / "bdd" / "baseline.json").read_text() == outcome["baseline"]


@then("the spec ratchet passes with that finding recorded")
def ratchet_passes(repo):
    gate = run([sys.executable, "tools/bdd/check_specs.py"], cwd=repo)
    allowed = json.loads((repo / "tools" / "bdd" / "baseline.json").read_text())["targets"]["tests"]["allowed"]
    assert (gate.returncode, allowed["error"]) == (0, 1)


@then("the check fails naming the changed script")
def check_fails(outcome):
    result = outcome["result"]
    assert result.returncode == 1 and MANAGED_SCRIPT in result.stdout


@then("the check passes")
def check_passes(outcome):
    assert outcome["result"].returncode == 0, outcome["result"].stdout


@then("the commit declares that no AI assisted")
def commit_declares_none(repo):
    message = run(["git", "log", "-1", "--format=%B"], cwd=repo).stdout
    assert "AI-Assisted: none" in message.splitlines()
