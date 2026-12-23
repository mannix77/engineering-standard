"""tools/version_check.py: the version rules a machine can check (ENGINEERING_STANDARD section 9)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

CHECK = Path(__file__).resolve().parents[1] / "template" / "tools" / "version_check.py"


def checked(root, *args):
    """Check the versions under `root`; return (exit code, output lines)."""
    result = subprocess.run([sys.executable, str(CHECK), *args], cwd=root, capture_output=True, text=True, timeout=30)
    return result.returncode, result.stdout.splitlines()


@pytest.mark.parametrize("text", ["1.2", "1.2.3.4", "v1.2.3", "1.2.3-rc1", "01.2.3", "1.2.x", "1.2.3 4.5.6"])
def test_should_refuse_a_version_that_is_not_three_numbers(tmp_path, text):
    (tmp_path / "VERSION").write_text(text + "\n")
    assert checked(tmp_path) == (1, [f"VERSION: {text!r} is not MAJOR.MINOR.PATCH"])


def test_should_refuse_an_empty_version(tmp_path):
    (tmp_path / "VERSION").write_text("\n")
    assert checked(tmp_path) == (1, ["VERSION: '' is not MAJOR.MINOR.PATCH"])


@pytest.mark.parametrize("text", ["0.0.0", "0.1.0", "10.20.30"])
def test_should_accept_three_numbers(tmp_path, text):
    (tmp_path / "VERSION").write_text(text + "\n")
    assert checked(tmp_path) == (0, [f"repository {text}"])


def test_should_report_every_problem_at_once(tmp_path):
    (tmp_path / "COMPONENTS").write_text("billing\nworker\n")
    (tmp_path / "billing").mkdir()
    (tmp_path / "billing" / "VERSION").write_text("one\n")
    assert checked(tmp_path) == (1, [
        "VERSION: missing; the repository has no version",
        "billing/VERSION: 'one' is not MAJOR.MINOR.PATCH",
        "worker/VERSION: missing; the component 'worker' has no version",
    ])


def test_should_skip_comments_in_the_component_list(tmp_path):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    (tmp_path / "COMPONENTS").write_text("# released on their own\n\nservices/billing/\n")
    (tmp_path / "services" / "billing").mkdir(parents=True)
    (tmp_path / "services" / "billing" / "VERSION").write_text("0.3.0\n")
    assert checked(tmp_path) == (0, ["repository 1.0.0", "services/billing 0.3.0"])


@pytest.mark.parametrize("line", [".", "..", "../elsewhere", "/srv/billing", "billing/../..", "/", "//"])
def test_should_refuse_a_component_outside_the_repository(tmp_path, line):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    (tmp_path / "COMPONENTS").write_text(line + "\n")
    assert checked(tmp_path) == (1, [f"COMPONENTS:1: {line!r} is not a directory inside the repository"])


def test_should_refuse_a_component_that_links_outside_the_repository(tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "VERSION").write_text("1.0.0\n")
    root = tmp_path / "project"
    root.mkdir()
    (root / "VERSION").write_text("1.0.0\n")
    (root / "COMPONENTS").write_text("billing\n")
    (root / "billing").symlink_to(outside, target_is_directory=True)
    assert checked(root) == (1, ["COMPONENTS:1: 'billing' is not a directory inside the repository"])


def test_should_accept_a_component_that_links_inside_the_repository(tmp_path):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    (tmp_path / "COMPONENTS").write_text("billing\n")
    (tmp_path / "services").mkdir()
    (tmp_path / "services" / "VERSION").write_text("0.3.0\n")
    (tmp_path / "billing").symlink_to(tmp_path / "services", target_is_directory=True)
    assert checked(tmp_path) == (0, ["repository 1.0.0", "billing 0.3.0"])


def test_should_refuse_a_component_listed_twice(tmp_path):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    (tmp_path / "COMPONENTS").write_text("billing\nbilling/\n")
    (tmp_path / "billing").mkdir()
    (tmp_path / "billing" / "VERSION").write_text("0.3.0\n")
    assert checked(tmp_path) == (1, ["COMPONENTS:2: 'billing' is listed twice"])


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "GIT_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_AUTHOR_NAME="Pat", GIT_AUTHOR_EMAIL="pat@example.com",
               GIT_COMMITTER_NAME="Pat", GIT_COMMITTER_EMAIL="pat@example.com")
    result = subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.fixture
def committed(tmp_path):
    """A git repository committed at version 1.4.1."""
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "VERSION").write_text("1.4.1\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "Earlier")
    return tmp_path


@pytest.mark.parametrize("lower", ["1.4.0", "1.3.9", "0.9.9"])
def test_should_refuse_a_repository_version_lower_than_the_base(committed, lower):
    (committed / "VERSION").write_text(lower + "\n")
    assert checked(committed, "--base", "HEAD") == (1, [f"VERSION: {lower} is lower than 1.4.1 on HEAD"])


@pytest.mark.parametrize("same_or_higher", ["1.4.1", "1.4.2", "1.10.0", "2.0.0"])
def test_should_accept_a_repository_version_not_lower_than_the_base(committed, same_or_higher):
    (committed / "VERSION").write_text(same_or_higher + "\n")
    assert checked(committed, "--base", "HEAD") == (0, [f"repository {same_or_higher}"])


def test_should_accept_a_component_the_base_did_not_have(committed):
    (committed / "COMPONENTS").write_text("worker\n")
    (committed / "worker").mkdir()
    (committed / "worker" / "VERSION").write_text("0.0.1\n")
    assert checked(committed, "--base", "HEAD") == (0, ["repository 1.4.1", "worker 0.0.1"])


def test_should_check_what_is_staged_when_asked(committed):
    (committed / "VERSION").write_text("banana\n")
    git(committed, "add", "VERSION")
    (committed / "VERSION").write_text("1.5.0\n")
    assert checked(committed, "--staged") == (1, ["VERSION: 'banana' is not MAJOR.MINOR.PATCH"])


def test_should_report_a_version_removed_from_the_commit(committed):
    git(committed, "rm", "-q", "VERSION")
    assert checked(committed, "--staged") == (1, ["VERSION: missing; the repository has no version"])


def test_should_say_a_version_left_on_disk_is_not_staged(committed):
    git(committed, "rm", "-q", "--cached", "VERSION")
    assert checked(committed, "--staged") == (1, ["VERSION: not staged; run: git add VERSION"])


def test_should_say_a_component_version_on_disk_is_not_staged(committed):
    (committed / "COMPONENTS").write_text("worker\n")
    (committed / "worker").mkdir()
    (committed / "worker" / "VERSION").write_text("0.0.1\n")
    git(committed, "add", "COMPONENTS")
    assert checked(committed, "--staged") == (1, ["worker/VERSION: not staged; run: git add worker/VERSION"])


def test_should_say_a_component_list_on_disk_is_not_staged(committed):
    (committed / "COMPONENTS").write_text("worker\n")
    (committed / "worker").mkdir()
    (committed / "worker" / "VERSION").write_text("bad\n")
    assert checked(committed, "--staged") == (1, ["COMPONENTS: not staged; run: git add COMPONENTS"])


def test_should_read_the_version_of_a_component_that_is_its_own_repository(committed):
    worker = committed / "worker"
    worker.mkdir()
    git(worker, "init", "-q", "-b", "main")
    (worker / "VERSION").write_text("1.0.0\n")
    git(worker, "add", "-A")
    git(worker, "commit", "-q", "-m", "Worker")
    (committed / "COMPONENTS").write_text("worker\n")
    git(committed, "-c", "advice.addEmbeddedRepo=false", "add", "-A")
    assert checked(committed, "--staged") == (0, ["repository 1.4.1", "worker 1.0.0"])


@pytest.fixture
def behind(committed):
    """A branch at 1.4.1 whose main branch has since moved on to 2.0.0."""
    git(committed, "checkout", "-q", "-b", "feature")
    git(committed, "checkout", "-q", "main")
    (committed / "VERSION").write_text("2.0.0\n")
    git(committed, "commit", "-q", "-a", "-m", "Main moves on")
    git(committed, "checkout", "-q", "feature")
    return committed


def test_should_accept_a_branch_that_is_behind_a_base_whose_version_rose(behind):
    assert checked(behind, "--staged", "--base", "main") == (0, ["repository 1.4.1"])


def test_should_refuse_a_version_lower_than_where_the_branch_left_the_base(behind):
    (behind / "VERSION").write_text("1.4.0\n")
    assert checked(behind, "--base", "main") == (1, ["VERSION: 1.4.0 is lower than 1.4.1 on main"])


def test_should_refuse_a_base_that_is_not_a_commit(committed):
    assert checked(committed, "--base", "nowhere") == (2, ["version_check: nowhere is not a commit in this repository"])
