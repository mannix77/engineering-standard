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


def test_should_read_the_body_of_a_test_whose_signature_spans_lines(tmp_path):
    source = "async def test_should_return_existing_status(\n    client,\n):\n    assert await client.status() == 200\n"
    assert lint(sample(tmp_path, "test_sample.py", source)) == (0, [])


def test_should_read_the_body_of_a_test_with_a_default_spread_over_lines(tmp_path):
    source = ("def test_should_accept_the_default(\n    options=dict(\n        retries=3,\n    ),\n) -> None:\n"
              "    assert options['retries'] == 3\n")
    assert lint(sample(tmp_path, "test_sample.py", source)) == (0, [])


def test_should_see_the_assertion_in_a_kotlin_test_written_as_an_expression(tmp_path):
    source = 'class SampleTest {\n    @Test\n    fun shouldRejectInvalidValue() = assertFails {\n        parse("bad")\n    }\n}\n'
    assert lint(sample(tmp_path, "SampleTest.kt", source)) == (0, [])


def test_should_count_one_assertion_when_annotation_arguments_hold_a_brace(tmp_path):
    source = ('class SampleTest {\n    @Test(groups = {"fast"}) public void shouldAcceptValidValue() {\n'
              "        assertTrue(valid());\n    }\n}\n")
    assert lint(sample(tmp_path, "SampleTest.java", source)) == (0, [])


def test_should_tell_a_comment_marker_inside_a_string_from_a_comment(tmp_path):
    source = ('class SampleTest {\n    @ParameterizedTest(name = "/*") /* */ @DisplayName(") foo(")\n'
              "    public void shouldAcceptEmptyInput() { assertTrue(true); }\n}\n")
    assert lint(sample(tmp_path, "SampleTest.java", source)) == (0, [])


def test_should_not_read_a_trailing_comment_as_code(tmp_path):
    source = "def test_should_accept_zero():\n    value = 0  # used for the comparison, if any\n    assert value == 0\n"
    assert lint(sample(tmp_path, "test_sample.py", source)) == (0, [])


def test_should_check_a_java_test_that_follows_two_annotations_on_one_line(tmp_path):
    source = 'class SampleTest {\n    @Test @DisplayName("rejects (empty) input") public void shouldRejectEmptyInput() {}\n}\n'
    assert lint(sample(tmp_path, "SampleTest.java", source)) == (1, ["no-assertion"])


@pytest.mark.parametrize("declaration", [
    "fun `should reject ( invalid input`() { assertTrue(rejected()) }",
    "fun shouldAddTwoNumbers(): Unit = assertEquals(2, add(1, 1))",
    "fun shouldAcceptValidValue() =\n        assertTrue(valid())",
])
def test_should_see_the_assertion_in_a_kotlin_test_however_it_is_declared(tmp_path, declaration):
    source = "class SampleTest {\n    @Test\n    %s\n\n    @Test\n    fun shouldAlsoPass() { assertTrue(true) }\n}\n" % declaration
    assert lint(sample(tmp_path, "SampleTest.kt", source)) == (0, [])


def test_should_ignore_a_comment_inside_a_signature(tmp_path):
    source = "def test_should_accept_default(\n    value=1,  # caller's default\n    ):\n    assert value == 1\n"
    assert lint(sample(tmp_path, "test_sample.py", source)) == (0, [])


def test_should_not_take_a_hash_inside_a_string_for_a_comment(tmp_path):
    source = 'def test_should_accept_a_quoted_hash():\n    value = "\\"#"; assert value\n'
    assert lint(sample(tmp_path, "test_sample.py", source)) == (0, [])
