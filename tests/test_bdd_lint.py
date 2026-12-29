"""tools/bdd/bdd_lint.py and example_map.py: findings they must report, and failures they must not hide."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "template" / "tools" / "bdd"
SCENARIO = """
  Scenario: Member pays with points
    Given a member has 100 points
    When the member pays with points
    Then the order is confirmed
"""


def lint(*paths):
    """Run the feature linter; return (exit code, [rule, ...])."""
    result = subprocess.run([sys.executable, str(TOOLS / "bdd_lint.py"), "--format", "json", *map(str, paths)],
                            capture_output=True, text=True, timeout=30)
    rules = [finding["rule"] for finding in json.loads(result.stdout)["findings"]] if result.stdout.strip() else []
    return result.returncode, rules


def feature(tmp_path, text, name="sample.feature"):
    target = tmp_path / name
    target.write_text(text)
    return target


def check_map(tmp_path, text):
    """Check an example map; return (exit code, output)."""
    target = tmp_path / "story.map.md"
    target.write_text(text)
    result = subprocess.run([sys.executable, str(TOOLS / "example_map.py"), "check", str(target)],
                            capture_output=True, text=True, timeout=30)
    return result.returncode, result.stdout


def test_should_pass_a_well_formed_feature(tmp_path):
    code, rules = lint(feature(tmp_path, "Feature: Paying with points\n" + SCENARIO))
    assert (code, "or-conjunction" in rules, "missing-action" in rules) == (0, False, False)


def test_should_flag_a_choice_in_a_step_that_also_mentions_an_order(tmp_path):
    text = ("Feature: Changing an order\n\n  Scenario: Customer changes an order\n    Given a placed order\n"
            "    When the customer cancels or changes an order\n    Then the order is updated\n")
    assert "or-conjunction" in lint(feature(tmp_path, text))[1]


def test_should_flag_a_choice_in_a_background_step(tmp_path):
    text = "Feature: Paying with points\n\n  Background:\n    Given a member has points or vouchers\n" + SCENARIO
    assert "or-conjunction" in lint(feature(tmp_path, text))[1]


def test_should_count_the_rows_of_every_examples_table_of_an_outline(tmp_path):
    text = ("Feature: Paying with points\n\n  Scenario Outline: Member pays with <points> points\n"
            "    Given a member has <points> points\n    When the member pays with points\n    Then the order is <outcome>\n\n"
            "    Examples: enough\n      | description   | points | outcome   |\n      | exactly enough | 100    | confirmed |\n\n"
            "    Examples: too few\n      | description | points | outcome  |\n      | one short   | 99     | refused  |\n")
    code, rules = lint(feature(tmp_path, text))
    assert (code, "pointless-outline" in rules) == (0, False)


def test_should_still_flag_an_outline_with_a_single_row_in_all(tmp_path):
    text = ("Feature: Paying with points\n\n  Scenario Outline: Member pays with <points> points\n"
            "    Given a member has <points> points\n    When the member pays with points\n    Then the order is confirmed\n\n"
            "    Examples:\n      | description    | points |\n      | exactly enough | 100    |\n")
    assert lint(feature(tmp_path, text))[1].count("pointless-outline") == 1


@pytest.mark.parametrize("tagged", ["@manual\nFeature: Checks by hand\n\n  Scenario: Reviewer reads the release notes\n",
                                    "Feature: Checks by hand\n\n  @manual\n  Rule: Some checks are made by a person\n\n"
                                    "    Scenario: Reviewer reads the release notes\n"])
def test_should_apply_a_tag_on_the_feature_or_rule_to_the_scenarios_under_it(tmp_path, tagged):
    text = tagged + "    Given a release candidate\n    Then the notes describe every change\n"
    code, rules = lint(feature(tmp_path, text))
    assert (code, "missing-action" in rules) == (0, False)


def test_should_fail_when_a_path_it_was_given_does_not_exist(tmp_path):
    clean = feature(tmp_path, "Feature: Paying with points\n" + SCENARIO)
    assert lint(clean, tmp_path / "missing.feature")[0] == 2


def test_should_fail_when_a_feature_file_cannot_be_read(tmp_path):
    folder = tmp_path / "features"
    folder.mkdir()
    # A link to nothing: nobody can read it, root included.
    (folder / "sample.feature").symlink_to(folder / "gone.feature")
    assert lint(folder)[0] == 2


@pytest.mark.parametrize("line, complaint", [
    ("## Rule:   ", "Rule has no text"),
    ("- Example:   ", "Example has no title"),
])
def test_should_refuse_a_heading_in_an_example_map_that_says_nothing(tmp_path, line, complaint):
    text = ("# Story: Paying with points\n\n## Rule: Points pay for an order\n- Example: The one with enough points\n"
            "  - Action: the member pays\n  - Outcome: the order is confirmed\n\n" + line + "\n"
            "  - Action: the member pays\n  - Outcome: the order is refused\n")
    code, output = check_map(tmp_path, text)
    assert (code, complaint in output) == (1, True)


def test_should_treat_a_blank_part_of_an_example_as_missing(tmp_path):
    text = ("# Story: Paying with points\n\n## Rule: Points pay for an order\n- Example: The one with enough points\n"
            "  - Action:   \n  - Outcome: the order is confirmed\n")
    code, output = check_map(tmp_path, text)
    assert (code, "is missing: action" in output) == (1, True)


def test_should_flag_journeys_mixed_with_examples_when_the_tag_sits_on_a_rule(tmp_path):
    text = ("Feature: Paying with points\n\n  @journey\n  Rule: A member can pay end to end\n\n"
            "    Scenario: Member earns then spends points\n      Given a new member\n      When the member shops twice\n"
            "      Then the second order is paid with points\n\n  Rule: Points pay for an order\n" + SCENARIO)
    code, rules = lint(feature(tmp_path, text))
    assert (code, "journey-mixed" in rules) == (0, True)


def formulate(tmp_path, text):
    """Turn an example map into a feature file; return (exit code, the feature files written)."""
    target = tmp_path / "story.map.md"
    target.write_text(text)
    result = subprocess.run([sys.executable, str(TOOLS / "example_map.py"), "formulate", str(target),
                             "-o", str(tmp_path / "features")], capture_output=True, text=True, timeout=30)
    return result.returncode, sorted(path.name for path in (tmp_path / "features").glob("*.feature"))


@pytest.mark.parametrize("heading", ["## Rule:   ", "- Example:   "])
def test_should_not_write_a_feature_from_a_map_with_a_heading_that_says_nothing(tmp_path, heading):
    text = ("# Story: Paying with points\n\n## Rule: Points pay for an order\n- Example: The one with enough points\n"
            "  - Action: the member pays\n  - Outcome: the order is confirmed\n\n" + heading + "\n"
            "  - Action: the member pays\n  - Outcome: the order is refused\n")
    code, written = formulate(tmp_path, text)
    assert (code != 0, written) == (True, [])


def test_should_write_a_feature_from_a_complete_map(tmp_path):
    text = ("# Story: Paying with points\n\n## Rule: Points pay for an order\n- Example: The one with enough points\n"
            "  - Action: the member pays\n  - Outcome: the order is confirmed\n")
    code, written = formulate(tmp_path, text)
    assert (code, len(written)) == (0, 1)
