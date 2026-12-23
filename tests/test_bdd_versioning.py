"""Step definitions for tests/features/versioning.feature. Each scenario gets its own git repository."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

ROOT = Path(__file__).resolve().parents[1]
ADOPT = ROOT / "bin" / "adopt"

scenarios("features/versioning.feature")


def run(args, cwd, env=None, timeout=60):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)


def git_env():
    """An environment with no AI session and no user git configuration."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "GIT_"))}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_AUTHOR_NAME="Pat", GIT_AUTHOR_EMAIL="pat@example.com",
               GIT_COMMITTER_NAME="Pat", GIT_COMMITTER_EMAIL="pat@example.com")
    return env


def adopted(repo):
    result = run([sys.executable, str(ADOPT), str(repo)], cwd=repo)
    assert result.returncode == 0, result.stderr
    return result


def commit_all(repo):
    env = git_env()
    assert run(["git", "add", "-A"], cwd=repo, env=env).returncode == 0
    committed = run(["git", "commit", "-q", "--no-verify", "-m", "Earlier"], cwd=repo, env=env)
    assert committed.returncode == 0, committed.stderr


def component(repo, name, version):
    """Declare a component and give it a version."""
    with open(repo / "COMPONENTS", "a") as handle:
        handle.write(name + "\n")
    (repo / name).mkdir(exist_ok=True)
    (repo / name / "VERSION").write_text(version + "\n")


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

@given("a repository with no version")
def repository_without_version(repo):
    assert not (repo / "VERSION").exists()


@given(parsers.parse("a repository at version {version}"))
def repository_at_version(repo, version):
    (repo / "VERSION").write_text(version + "\n")


@given("an adopted repository whose version has been removed")
def adopted_without_version(repo):
    adopted(repo)
    assert (repo / "VERSION").read_text() == "0.1.0\n"  # it was there before it was removed
    (repo / "VERSION").unlink()


@given(parsers.parse('an adopted repository whose version reads "{text}"'))
def adopted_with_bad_version(repo, text):
    adopted(repo)
    (repo / "VERSION").write_text(text + "\n")


@given(parsers.parse("an adopted repository at version {version}"))
def adopted_at_version(repo, version):
    adopted(repo)
    (repo / "VERSION").write_text(version + "\n")


@given("an adopted repository with a billing service at 1.4.0 beside a worker at 0.2.1")
def adopted_with_two_components(repo):
    adopted(repo)
    component(repo, "billing", "1.4.0")
    component(repo, "worker", "0.2.1")


@given(parsers.parse('an adopted repository whose worker\'s version reads "{text}"'))
def adopted_with_bad_component(repo, text):
    adopted(repo)
    component(repo, "billing", "1.4.0")
    component(repo, "worker", text)


@given("an adopted repository that declares a worker with no version")
def adopted_with_unversioned_component(repo):
    adopted(repo)
    component(repo, "billing", "1.4.0")
    component(repo, "worker", "0.2.1")
    (repo / "worker" / "VERSION").unlink()


@given(parsers.parse("an adopted repository whose billing service went from {before} to {after}"))
def adopted_with_changed_component(repo, before, after):
    adopted(repo)
    component(repo, "billing", before)
    commit_all(repo)
    (repo / "billing" / "VERSION").write_text(after + "\n")


def stage_version(repo, version):
    (repo / "VERSION").write_text(version + "\n")
    assert run(["git", "add", "VERSION"], cwd=repo, env=git_env()).returncode == 0


@given("an adopted repository committed at 0.1.0 with 0.0.9 staged")
def adopted_with_lower_version_staged(repo):
    adopted(repo)
    commit_all(repo)
    assert run(["git", "show", "HEAD:VERSION"], cwd=repo).stdout == "0.1.0\n"
    stage_version(repo, "0.0.9")


@given("an adopted repository committed at 0.1.0 with 0.0.9 staged under a working copy at 0.2.0")
def adopted_with_lower_version_hidden(repo):
    adopted(repo)
    commit_all(repo)
    assert run(["git", "show", "HEAD:VERSION"], cwd=repo).stdout == "0.1.0\n"
    stage_version(repo, "0.0.9")
    (repo / "VERSION").write_text("0.2.0\n")


@given("an adopted repository whose version is not staged")
def adopted_with_unstaged_version(repo):
    adopted(repo)
    assert (repo / "VERSION").read_text() == "0.1.0\n"
    assert run(["git", "add", "CLAUDE.md"], cwd=repo, env=git_env()).returncode == 0


@given("a branch that raised 0.1.0 to 2.0.0 by mistake with 0.2.0 staged")
def branch_with_mistaken_version(repo):
    adopted(repo)
    commit_all(repo)
    assert run(["git", "show", "main:VERSION"], cwd=repo).stdout == "0.1.0\n"
    assert run(["git", "checkout", "-q", "-b", "feature"], cwd=repo, env=git_env()).returncode == 0
    (repo / "VERSION").write_text("2.0.0\n")
    commit_all(repo)
    stage_version(repo, "0.2.0")


# --- action ----------------------------------------------------------------

@when("the owner adopts the standard")
def owner_adopts(repo, outcome):
    outcome["result"] = adopted(repo)


@when("the staged change is committed")
def staged_change_committed(repo, outcome):
    outcome["result"] = run(["git", "commit", "-q", "-m", "Lower the version"], cwd=repo, env=git_env())


@when("the versions are checked")
def versions_checked(repo, outcome):
    outcome["result"] = run([sys.executable, "tools/version_check.py"], cwd=repo)


@when("the versions are checked against the earlier commit")
def versions_checked_against_commit(repo, outcome):
    outcome["result"] = run([sys.executable, "tools/version_check.py", "--base", "HEAD"], cwd=repo, env=git_env())


# --- outcome ---------------------------------------------------------------

def report(outcome):
    """(exit code, output lines) of the version check."""
    result = outcome["result"]
    return result.returncode, result.stdout.splitlines()


@then(parsers.parse("the repository is at version {version}"))
def repository_version_is(repo, version):
    assert (repo / "VERSION").read_text() == version + "\n"


@then("the check fails saying the repository has no version")
def fails_without_repository_version(outcome):
    assert report(outcome) == (1, ["VERSION: missing; the repository has no version"])


@then("the check fails naming the repository's version")
def fails_on_repository_version(outcome):
    assert report(outcome) == (1, ["VERSION: 'latest' is not MAJOR.MINOR.PATCH"])


@then(parsers.parse("the check passes reporting the repository at {version}"))
def passes_with_repository(outcome, version):
    assert report(outcome) == (0, [f"repository {version}"])


@then("the check passes reporting each component's version")
def passes_with_components(outcome):
    assert report(outcome) == (0, ["repository 0.1.0", "billing 1.4.0", "worker 0.2.1"])


@then("the check fails naming the worker's version")
def fails_on_worker_version(outcome):
    assert report(outcome) == (1, ["worker/VERSION: 'v2' is not MAJOR.MINOR.PATCH"])


@then("the check fails saying the worker has no version")
def fails_without_worker_version(outcome):
    assert report(outcome) == (1, ["worker/VERSION: missing; the component 'worker' has no version"])


@then("the check fails naming the billing service's version")
def fails_on_lowered_version(outcome):
    assert report(outcome) == (1, ["billing/VERSION: 1.3.9 is lower than 1.4.0 on HEAD"])


@then(parsers.parse("the check passes reporting the billing service at {version}"))
def passes_with_raised_version(outcome, version):
    assert report(outcome) == (0, ["repository 0.1.0", f"billing {version}"])


@then(parsers.parse("the owner is told that version {version} needs fixing"))
def told_version_needs_fixing(repo, outcome, version):
    told = outcome["result"].stdout.splitlines()[-1]
    assert ((repo / "VERSION").read_text(), told) == (version + "\n", f"VERSION: '{version}' is not MAJOR.MINOR.PATCH")


@then("the commit is refused naming the repository's version")
def commit_refused(repo, outcome):
    result = outcome["result"]
    committed = run(["git", "show", "HEAD:VERSION"], cwd=repo).stdout
    assert (result.returncode, result.stderr.splitlines(), committed) == (
        1, ["VERSION: 0.0.9 is lower than 0.1.0 on main"], "0.1.0\n")


@then("the commit is refused saying the version is not staged")
def commit_refused_unstaged(outcome):
    result = outcome["result"]
    assert (result.returncode, result.stderr.splitlines()) == (
        1, ["VERSION: not staged; run: git add VERSION"])


@then(parsers.parse("the branch is at version {version}"))
def branch_version_is(repo, outcome, version):
    committed = run(["git", "show", "HEAD:VERSION"], cwd=repo).stdout
    assert (outcome["result"].returncode, committed) == (0, version + "\n")


@then("the owner is told to replace 0.1.0 with the project's real version")
def told_version_is_assumed(outcome):
    assert ("VERSION started at 0.1.0. If the project already has a version (a package manifest, a release "
            "tag), put that in VERSION before committing.") in outcome["result"].stdout.splitlines()
