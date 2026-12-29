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


@pytest.mark.parametrize("source", [
    'def test_x():\n    assert time.strftime("%Y", time.gmtime(0)) == "1970"\n',
    "def test_x():\n    assert time.gmtime(86400).tm_mday == 2\n",
])
def test_should_accept_a_conversion_of_a_fixed_time(tmp_path, source):
    assert findings(tmp_path, source) == (0, [])


@pytest.mark.parametrize("source, rule", [
    ("from time import sleep\n\ndef test_x():\n    sleep(1)\n", "sleep"),
    ("import time as t\n\ndef test_x():\n    stamp = t.time()\n", "wall-clock"),
    ("from datetime import datetime as dt\n\ndef test_x():\n    stamp = dt.now()\n", "wall-clock"),
    ("from time import time as now\n\ndef test_x():\n    stamp = now()\n", "wall-clock"),
])
def test_should_flag_a_clock_read_or_sleep_reached_through_an_import_alias(tmp_path, source, rule):
    assert findings(tmp_path, source) == (1, [(4, rule)])


@pytest.mark.parametrize("call", ["time.gmtime()", 'time.strftime("%Y")', "time.localtime(0)"])
def test_should_flag_a_conversion_that_still_depends_on_the_machine(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    stamp = {call}\n") == (1, [(2, "wall-clock")])


def test_should_fail_when_a_path_it_was_given_does_not_exist(tmp_path):
    result = subprocess.run([sys.executable, str(LINTER), str(tmp_path / "no-such-folder")],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 2


def test_should_not_take_a_local_module_for_the_standard_one(tmp_path):
    assert findings(tmp_path, "from .time import sleep\n\ndef test_x():\n    sleep(1)\n") == (0, [])


@pytest.mark.parametrize("call", ["time.gmtime(None)", 'time.strftime("%Y", None)', "time.gmtime(secs=None)",
                                  "time.gmtime(*())", 'time.strftime("%Y", *())', "time.gmtime(stamp)"])
def test_should_flag_a_conversion_given_no_time_to_convert(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    stamp = {call}\n") == (1, [(2, "wall-clock")])


def test_should_keep_an_alias_inside_the_function_that_imports_it(tmp_path):
    source = ("import time\n\ndef test_clock():\n    stamp = time.time()\n\n"
              "def helper():\n    import datetime as time\n    return time\n")
    assert findings(tmp_path, source) == (1, [(4, "wall-clock")])


def test_should_resolve_an_alias_imported_inside_the_test_itself(tmp_path):
    source = "def test_x():\n    from time import sleep as nap\n    nap(1)\n"
    assert findings(tmp_path, source) == (1, [(3, "sleep")])


@pytest.mark.parametrize("call", ['time.gmtime({}.get("timestamp"))', "time.gmtime(load_stamp())",
                                  'time.strftime("%Y", load_time())'])
def test_should_flag_a_conversion_of_a_value_it_cannot_see(tmp_path, call):
    assert findings(tmp_path, f"def test_x():\n    stamp = {call}\n") == (1, [(2, "wall-clock")])


def test_should_not_let_a_helpers_own_import_hide_a_clock_read_in_a_test(tmp_path):
    source = ("def helper():\n    import datetime as t\n    return t\n\n"
              "import time as t\n\ndef test_clock():\n    stamp = t.time()\n")
    assert findings(tmp_path, source) == (1, [(8, "wall-clock")])


def test_should_use_the_later_of_two_imports_under_one_name(tmp_path):
    source = "import datetime as clock\nimport time as clock\n\ndef test_clock():\n    stamp = clock.time()\n"
    assert findings(tmp_path, source) == (1, [(5, "wall-clock")])


def test_should_check_a_default_value_with_the_names_outside_the_function(tmp_path):
    source = ("import time as clock\n\ndef test_capture(now=clock.time()):\n    import datetime as clock\n"
              "    assert now\n")
    assert findings(tmp_path, source) == (1, [(3, "wall-clock")])


def test_should_not_read_a_default_value_with_the_functions_own_imports(tmp_path):
    source = ("import datetime as clock\n\ndef test_capture(at=clock.time(12, 0)):\n    import time as clock\n"
              "    assert at\n")
    assert findings(tmp_path, source) == (0, [])


@pytest.mark.skipif(sys.version_info < (3, 12), reason="type parameters arrived in Python 3.12")
def test_should_flag_a_sleep_in_the_bound_of_a_type_parameter(tmp_path):
    source = "import time\n\ndef helper[T: time.sleep(1)]():\n    pass\n\ndef test_x():\n    assert helper\n"
    assert findings(tmp_path, source) == (1, [(3, "sleep")])
