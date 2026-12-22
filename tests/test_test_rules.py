"""tools/test_rules.py: the test rules a machine can check (ENGINEERING_STANDARD section 2, rules 10, 12, 13)."""
import subprocess
import sys
from pathlib import Path

import pytest

LINTER = Path(__file__).resolve().parents[1] / "template" / "tools" / "test_rules.py"


def findings(tmp_path, source):
    """Lint one test file; return (exit code, [(line, rule), ...])."""
    target = tmp_path / "tests" / "test_sample.py"
    target.parent.mkdir(exist_ok=True)
    target.write_text(source)
    result = subprocess.run([sys.executable, str(LINTER), str(target.parent)], capture_output=True, text=True, timeout=30)
    found = []
    for line in result.stdout.splitlines():
        if line.startswith(str(target)):
            location, rule = line.split()[:2]
            found.append((int(location.rsplit(":", 1)[1]), rule))
    return result.returncode, found


@pytest.mark.parametrize("call", [
    "time.time()", "datetime.now()", "datetime.datetime.now(timezone.utc)", "datetime.utcnow()",
    "date.today()", "time.monotonic()",
])
def test_should_flag_a_test_that_reads_the_clock(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    stamp = {call}\n") == (1, [(2, "wall-clock")])


@pytest.mark.parametrize("call", ["time.sleep(1)", "asyncio.sleep(0.5)"])
def test_should_flag_a_test_that_sleeps(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    {call}\n") == (1, [(2, "sleep")])


@pytest.mark.parametrize("call", [
    "requests.get('https://example.com')", "urllib.request.urlopen('https://example.com')",
    "socket.create_connection(('example.com', 80))", "httpx.get('https://example.com')",
])
def test_should_flag_a_test_that_reaches_the_network(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    {call}\n") == (1, [(2, "network")])


def test_should_flag_a_test_class_that_inherits_another_test_class(tmp_path):
    source = "class TestBase:\n    def test_a(self):\n        assert True\n\n\nclass TestChild(TestBase):\n    pass\n"
    assert findings(tmp_path, source) == (1, [(6, "inherits-tests")])


def test_should_accept_a_framework_base_class(tmp_path):
    source = "import unittest\n\n\nclass TestThing(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\n"
    assert findings(tmp_path, source) == (0, [])


def test_should_accept_an_exception_that_gives_its_reason(tmp_path):
    source = "def test_x():\n    stamp = time.time()  # test-rules: allow measuring real elapsed time\n"
    assert findings(tmp_path, source) == (0, [])


def test_should_refuse_an_exception_without_a_reason(tmp_path):
    source = "def test_x():\n    stamp = time.time()  # test-rules: allow\n"
    assert findings(tmp_path, source) == (1, [(2, "wall-clock")])


def test_should_ignore_the_clock_when_it_is_only_mentioned_in_text(tmp_path):
    source = 'def test_x():\n    note = "call time.time() later"  # not time.sleep(1)\n    assert note\n'
    assert findings(tmp_path, source) == (0, [])


def test_should_accept_a_clean_test(tmp_path):
    assert findings(tmp_path, "def test_x(now=1700000000.0):\n    assert now > 0\n") == (0, [])


def test_should_fail_loudly_on_a_file_it_cannot_parse(tmp_path):
    target = tmp_path / "test_broken.py"
    target.write_text("def test_x(:\n")
    result = subprocess.run([sys.executable, str(LINTER), str(tmp_path)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, "cannot check" in result.stderr and "test_broken.py" in result.stderr) == (2, True)
