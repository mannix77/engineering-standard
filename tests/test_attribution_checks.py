"""The AI-attribution checks: they must refuse what they cannot verify, and read only real trailers."""
import os
import subprocess
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "template"
SCRIPTS = TEMPLATE / "scripts" / "ai-attribution"
HOOKS = TEMPLATE / ".githooks"
REAL = "AI-Model: a-model\nAI-Session: session-1\nAI-Transcript: local-archive/session-1.jsonl\n"


def run(arguments, cwd, env, text=None):
    return subprocess.run(arguments, cwd=cwd, env=env, input=text, capture_output=True, text=True, timeout=30)


@pytest.fixture
def repo(tmp_path):
    """An empty repository with an author, and a home folder of its own. Returns (path, environment)."""
    path, home = tmp_path / "repo", tmp_path / "home"
    path.mkdir()
    home.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "A Person", "GIT_AUTHOR_EMAIL": "person@example.test",
           "GIT_COMMITTER_NAME": "A Person", "GIT_COMMITTER_EMAIL": "person@example.test"}
    run(["git", "init", "-q", "-b", "main", str(path)], path, env)
    run(["git", "config", "ai.model", "a-model"], path, env)
    return path, env


def commit(repo, message):
    path, env = repo
    return run(["git", "commit", "-q", "--allow-empty", "-m", message], path, env)


def check(repo, base, head="HEAD"):
    path, env = repo
    return run(["bash", str(SCRIPTS / "check-commits.sh"), base, head], path, env).returncode


def trailer_block(repo, message):
    path, env = repo
    return run(["bash", str(SCRIPTS / "trailer-block.sh")], path, env, text=message).stdout


def stamped(repo, message, hook="prepare-commit-msg", source=()):
    """Run a hook on `message` inside an AI session; return the message as the hook left it."""
    path, env = repo
    target = path / "MESSAGE"
    target.write_text(message)
    session = {**env, "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "session-1"}
    result = run(["bash", str(HOOKS / hook), str(target), *source], path, session)
    # A hook that fails makes git refuse the commit; an unchanged message would hide that.
    if result.returncode:
        raise AssertionError(f"{hook} exited {result.returncode}: {result.stderr}")
    return target.read_text()


def audit(repo, before):
    path, env = repo
    return run(["bash", str(SCRIPTS / "audit-range.sh"), before], path, env).returncode


def with_placeholder(field):
    """The attribution block with `tbd` as the value of `field`."""
    return "".join(f"{field}: tbd\n" if line.startswith(field) else line + "\n" for line in REAL.splitlines())


def attribution_in(message):
    return [line for line in message.splitlines() if line.startswith("AI-")]


def test_should_accept_commits_that_carry_real_attribution(repo):
    commit(repo, "First\n\n" + REAL)
    commit(repo, "Second\n\n" + REAL)
    assert check(repo, "HEAD~1") == 0


def test_should_fail_when_the_range_cannot_be_read(repo):
    commit(repo, "Only commit\n\n" + REAL)
    assert check(repo, "HEAD~1") != 0


@pytest.mark.parametrize("field", ["AI-Session", "AI-Transcript"])
def test_should_refuse_a_placeholder_in_any_required_field(repo, field):
    commit(repo, "First\n\n" + REAL)
    commit(repo, "Second\n\n" + with_placeholder(field))
    assert check(repo, "HEAD~1") == 1


def test_should_leave_an_empty_field_empty_when_another_trailer_follows(repo):
    block = trailer_block(repo, "Subject\n\nAI-Model: a-model\nAI-Session: session-1\nAI-Transcript:\n"
                                "Co-authored-by: A Person <person@example.test>\n")
    assert block.splitlines()[2:] == ["AI-Transcript:", "Co-authored-by: A Person <person@example.test>"]


def test_should_attribute_a_commit_whose_message_quotes_the_trailer_format(repo):
    message = stamped(repo, "Document the format\n\nA commit carries lines such as:\n\nAI-Model: example\n\nand more prose.\n")
    assert message.rstrip().splitlines()[-3:] == REAL.splitlines()


def test_should_leave_a_message_alone_that_already_ends_with_attribution(repo):
    assert stamped(repo, "Subject\n\n" + REAL) == "Subject\n\n" + REAL


@pytest.mark.parametrize("hook", ["prepare-commit-msg", "commit-msg"])
def test_should_leave_an_empty_message_empty_so_git_abandons_the_commit(repo, hook):
    template = "\n# Please enter the commit message for your changes.\n# Lines starting with '#' are ignored.\n"
    assert stamped(repo, template, hook) == template


def test_should_attribute_a_message_typed_in_the_editor(repo):
    message = stamped(repo, "Typed in the editor\n\n# Please enter the commit message.\n", "commit-msg")
    assert attribution_in(message) == REAL.splitlines()


def test_should_audit_every_commit_on_a_first_push(repo):
    commit(repo, "Unattributed first commit")
    commit(repo, "Second\n\n" + REAL)
    assert audit(repo, "0" * 40) == 1


def test_should_fail_the_audit_when_the_previous_tip_is_gone(repo):
    commit(repo, "First\n\n" + REAL)
    commit(repo, "Second\n\n" + REAL)
    assert audit(repo, "1234567890" * 4) != 0


def test_should_pass_the_audit_when_every_pushed_commit_is_attributed(repo):
    commit(repo, "First\n\n" + REAL)
    first = run(["git", "rev-parse", "HEAD"], *repo).stdout.strip()
    commit(repo, "Second\n\n" + REAL)
    assert audit(repo, first) == 0


def test_should_leave_a_merge_commit_alone_after_the_editor_closes(repo):
    path, env = repo
    commit(repo, "First\n\n" + REAL)
    head = run(["git", "rev-parse", "HEAD"], path, env).stdout.strip()
    (path / ".git" / "MERGE_HEAD").write_text(head + "\n")
    assert stamped(repo, "Merge branch 'feature'\n", "commit-msg") == "Merge branch 'feature'\n"


def test_should_know_an_empty_message_whatever_the_comment_character(repo):
    path, env = repo
    run(["git", "config", "core.commentChar", ";"], path, env)
    template = "\n; Please enter the commit message for your changes.\n"
    assert stamped(repo, template) == template


def test_should_keep_a_message_line_that_starts_with_a_hash_when_comments_use_another_character(repo):
    path, env = repo
    run(["git", "config", "core.commentChar", ";"], path, env)
    assert attribution_in(stamped(repo, "#123 fix the parser\n")) == REAL.splitlines()


def test_should_keep_a_compact_no_assistance_line_apart_from_an_empty_field(repo):
    block = trailer_block(repo, "Subject\n\nAI-Transcript:\nAI-Assisted:none\n")
    assert block.splitlines() == ["AI-Transcript:", "AI-Assisted:none"]


def test_should_attribute_a_message_given_on_the_command_line_that_starts_with_a_hash(repo):
    message = stamped(repo, "#123 fix startup\n", source=("message",))
    assert attribution_in(message) == REAL.splitlines()


def test_should_keep_the_attribution_of_an_amended_commit_whose_message_ends_with_notes(repo):
    amended = "Subject\n\n" + REAL + "\nRelease notes added by a reviewer tool.\n"
    assert stamped(repo, amended, source=("commit", "HEAD")) == amended


def test_should_keep_a_statement_of_no_assistance_that_notes_follow(repo):
    amended = "Subject\n\nAI-Assisted: none\n\nRelease notes added by a reviewer tool.\n"
    assert stamped(repo, amended, source=("commit", "HEAD")) == amended
