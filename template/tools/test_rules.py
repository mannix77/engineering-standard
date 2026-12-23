#!/usr/bin/env python3
"""test_rules.py - the test rules a machine can check (docs/ENGINEERING_STANDARD.md, section 2).

    wall-clock      Rule 10. A test reads the clock or the machine's time zone. Pass `now` in.
    sleep           Rule 12. A test waits for time to pass. Wait on a condition with a timeout.
    network         Rule 12. A test reaches the network. Use a scripted transport or a fake.
    inherits-tests  Rule 13. A test class inherits another test class, so its tests run twice.

Unlike the spec linters this is a gate, not a ratchet: there is no baseline. A line that truly
needs an exception says why on that line:

    started = time.monotonic()  # test-rules: allow measuring real elapsed time

Python test files only (test_*.py, *_test.py, conftest.py). The other rules in section 2 need a
reader. No third-party dependencies.

Usage:
    python3 tools/test_rules.py [PATH ...]      default: tests
    python3 tools/test_rules.py --list-rules
"""
from __future__ import annotations

import ast
import os
import re
import sys

RULES = {
    "wall-clock": "reads the clock or the machine's time zone; pass `now` in (rule 10)",
    "sleep": "waits for time to pass; wait on a condition with a timeout (rule 12)",
    "network": "reaches the network; use a scripted transport or a fake (rule 12)",
    "inherits-tests": "inherits another test class, so its tests run twice; share helpers instead (rule 13)",
}

# Matched against the end of the dotted name being called, so `datetime.datetime.now` matches `datetime.now`.
CALLS = {
    "wall-clock": ("time.time", "time.time_ns", "time.monotonic", "time.perf_counter", "time.localtime",
                   "time.gmtime", "time.strftime", "datetime.now", "datetime.utcnow", "datetime.today",
                   "date.today"),
    "sleep": ("time.sleep", "asyncio.sleep"),
    "network": ("requests.get", "requests.post", "requests.put", "requests.patch", "requests.delete",
                "requests.head", "requests.request", "requests.Session", "httpx.get", "httpx.post",
                "httpx.put", "httpx.patch", "httpx.delete", "httpx.head", "httpx.request",
                "request.urlopen", "socket.create_connection", "socket.socket",
                "client.HTTPConnection", "client.HTTPSConnection"),
}
FRAMEWORK_BASES = ("TestCase", "IsolatedAsyncioTestCase", "AsyncTestCase")
ALLOW = re.compile(r"#\s*test-rules:\s*allow\s+\S")


def dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def matches(name: str, pattern: str) -> bool:
    return name == pattern or name.endswith("." + pattern)


def imported_names(tree: ast.AST) -> dict:
    """Local name -> the dotted name it was imported as."""
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    names[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:  # `from .time import x` is local
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def fixed_conversion(name: str, call: ast.Call) -> bool:
    """`time.gmtime(0)` and `time.strftime(fmt, time.gmtime(0))` convert a time they are given: no clock."""
    if matches(name, "time.gmtime"):
        position, keyword = 0, "secs"
    elif matches(name, "time.strftime"):
        position, keyword = 1, "t"
    else:
        return False
    given = call.args[position] if len(call.args) > position else next(
        (k.value for k in call.keywords if k.arg == keyword), None)
    # Exempt only a time that is plainly there: a number, or a value built in place (whose own
    # calls are checked separately). A missing argument, None, an unpacking or a variable may all
    # mean "now"; mark a real exception on its line instead.
    if isinstance(given, ast.Constant):
        return isinstance(given.value, (int, float)) and not isinstance(given.value, bool)
    return isinstance(given, (ast.Call, ast.Tuple))


def is_test_file(name: str) -> bool:
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def lint(path: str) -> list:
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    tree = ast.parse(source, filename=path)
    lines = source.splitlines()
    found = []

    def report(node: ast.AST, rule: str) -> None:
        if not ALLOW.search(lines[node.lineno - 1]):
            found.append((node.lineno, rule))

    names = imported_names(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = dotted(node.func)
            head, _, rest = name.partition(".")
            if head in names:  # `import time as t` / `from time import sleep`: use the real name
                name = names[head] + ("." + rest if rest else "")
            if name and fixed_conversion(name, node):
                continue
            for rule, patterns in CALLS.items():
                if name and any(matches(name, pattern) for pattern in patterns):
                    report(node, rule)
        elif isinstance(node, ast.ClassDef):
            for base in node.bases:
                leaf = dotted(base).rsplit(".", 1)[-1]
                if leaf not in FRAMEWORK_BASES and (leaf.startswith("Test") or leaf.endswith(("Test", "Tests"))):
                    report(node, "inherits-tests")
    return sorted(set(found))


def main(argv: list) -> int:
    if "--list-rules" in argv:
        for rule, text in RULES.items():
            print(f"{rule:15} {text}")
        return 0
    roots = [a for a in argv if not a.startswith("-")] or ["tests"]
    files = []
    for root in roots:
        if not os.path.exists(root):
            # A path that was asked for and is not there is a hole in the gate, not zero findings.
            print(f"test_rules: no such path: {root}", file=sys.stderr)
            return 2
        if os.path.isfile(root):
            files.append(root)
        for folder, _, names in os.walk(root):
            files += [os.path.join(folder, n) for n in names if is_test_file(n)]
    total = 0
    for path in sorted(files):
        try:
            results = lint(path)
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            # A file the linter cannot read is a hole in the gate, not a detail.
            print(f"test_rules: cannot check {path}: {exc}", file=sys.stderr)
            return 2
        for line, rule in results:
            print(f"{path}:{line} {rule} {RULES[rule]}")
        total += len(results)
    if total:
        print(f"\n{total} finding(s). Fix them, or mark a real exception on its line: "
              "# test-rules: allow <reason>")
        return 1
    print(f"test rules OK ({len(files)} file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
