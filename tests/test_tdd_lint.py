"""tools/bdd/tdd_lint.py: it must see every test, and must not report success for what it could not check."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

LINTER = Path(__file__).resolve().parents[1] / "template" / "tools" / "bdd" / "tdd_lint.py"


def lint(*paths):
    """Run the linter; return (exit code, [rule, ...])."""
    result = subprocess.run([sys.executable, str(LINTER), "--format", "json", *map(str, paths)],
                            capture_output=True, text=True, timeout=30)
    rules = [finding["rule"] for finding in json.loads(result.stdout)["findings"]] if result.stdout.strip() else []
    return result.returncode, rules


def sample(tmp_path, name, source):
    target = tmp_path / "tests" / name
    target.parent.mkdir(exist_ok=True)
    target.write_text(source)
    return target


def test_should_check_an_async_test(tmp_path):
    target = sample(tmp_path, "test_sample.py", "async def test_should_reject_empty_input():\n    pass\n")
    assert lint(target) == (1, ["no-assertion"])


def test_should_see_an_assertion_written_on_the_declaration_line(tmp_path):
    target = sample(tmp_path, "test_sample.py", "def test_should_accept_zero(): assert 0 == 0\n")
    assert lint(target) == (0, [])


def test_should_check_a_java_test_declared_on_the_same_line_as_its_annotation(tmp_path):
    target = sample(tmp_path, "SampleTest.java",
                       "class SampleTest {\n    @Test public void shouldRejectEmptyInput() {}\n}\n")
    assert lint(target) == (1, ["no-assertion"])


def test_should_fail_when_a_path_it_was_given_does_not_exist(tmp_path):
    clean = sample(tmp_path, "test_sample.py", "def test_should_accept_zero():\n    assert 0 == 0\n")
    assert lint(clean, tmp_path / "tests" / "test_missing.py")[0] == 2


def test_should_fail_when_a_file_cannot_be_read(tmp_path):
    folder = tmp_path / "tests"
    folder.mkdir()
    # A link to nothing: nobody can read it, root included.
    (folder / "test_sample.py").symlink_to(folder / "gone.py")
    assert lint(folder)[0] == 2


@pytest.mark.parametrize("arguments", ['name = "case :)"', 'name = /* ( */ "case"', 'name = "C:\\\\"',
                                       'name = "say \\"hi)\\""'])
def test_should_check_a_java_test_whatever_its_annotation_arguments_contain(tmp_path, arguments):
    source = "class SampleTest {\n    @ParameterizedTest(%s) public void shouldRejectEmptyInput() {}\n}\n" % arguments
    assert lint(sample(tmp_path, "SampleTest.java", source)) == (1, ["no-assertion"])


def test_should_not_take_a_java_test_named_should_for_an_assertion(tmp_path):
    target = sample(tmp_path, "SampleTest.java",
                    "class SampleTest {\n    @Test\n    public void shouldRejectEmptyInput() {\n    }\n}\n")
    assert lint(target) == (1, ["no-assertion"])
