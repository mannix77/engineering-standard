#!/usr/bin/env python3
"""tdd-lint - check that programmer tests read as specifications of behaviour.

The rules come from Dave Farley's "Implement BDD Best Practices / Beginners Guide
to TDD":

  - start every test name with "should"
  - use the Test Docs approach: <subject> should <do something>
  - test behaviours, not implementations
  - assert one thing per test - each test has one reason to fail
  - the cyclomatic complexity of a test should be 1

It is a heuristic reader, not a compiler: it finds test declarations by pattern and
reasons about the block that follows. Treat findings as prompts to look, not verdicts.

Supported: Python, JavaScript/TypeScript, Java, Kotlin, C#, Go, Ruby.

Usage:
    tdd_lint.py [PATH ...] [--strict] [--format {text,json}] [--only R] [--ignore R]
                [--max-lines N] [--list-rules]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import Iterable, Optional

ERROR, WARN, INFO = "error", "warn", "info"

RULES = {
    "no-assertion": (ERROR, "Test asserts nothing", "Farley, Test Structure"),
    "not-should": (WARN, "Test name does not start with 'should'", "Farley, Test Naming"),
    "vague-name": (WARN, "Test name does not describe a behaviour", "Farley, Test Naming"),
    "multiple-assertions": (WARN, "More than one assertion - one reason to fail", "Farley, Test Structure"),
    "branching-test": (WARN, "Control flow in a test - complexity should be 1", "Farley, Test Structure"),
    "tests-implementation": (WARN, "Name describes mechanism, not behaviour", "Farley, Test Structure"),
    "long-test": (INFO, "Test body is long - is it doing one thing?", "Farley, Test Structure"),
}

SEVERITY_ORDER = {ERROR: 0, WARN: 1, INFO: 2}
COLOURS = {ERROR: "\033[31m", WARN: "\033[33m", INFO: "\033[36m"}
RESET, BOLD, DIM = "\033[0m", "\033[1m", "\033[2m"

TEST_FILE_RE = re.compile(
    r"(^test_.*\.py$|.*_test\.py$|.*\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$|"
    r".*Tests?\.(java|kt|cs)$|.*Spec\.(java|kt)$|.*_test\.go$|.*_spec\.rb$|.*_test\.rb$)",
    re.IGNORECASE,
)
TEST_DIR_RE = re.compile(r"(^|/)(tests?|spec|specs|__tests__)(/|$)")

SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", "target",
             "build", "dist", "bin", "obj", "vendor", ".tox", "coverage"}

# --- declaration patterns ---------------------------------------------------

PY_DEF = re.compile(r"^(\s*)(?:async\s+)?def\s+(test_\w+|should_\w+)\s*\(")
RB_DEF = re.compile(r"^(\s*)(?:def\s+(test_\w+)|it\s+['\"](.+?)['\"]\s+do)")
JS_IT = re.compile(r"""^\s*(?:it|test|specify)(?:\.\w+)?\s*\(\s*(['"`])(.+?)\1""")
GO_FUNC = re.compile(r"^func\s+(Test\w+)\s*\(")
ANNOTATION = re.compile(r"^\s*[@\[](Test|Fact|Theory|TestMethod|ParameterizedTest|TestCase)\b")
JVM_METHOD = re.compile(r"^\s*(?:public|private|internal|protected|fun|void|async|static|\s)*[\w<>\[\],\s]*?\b(\w+)\s*\(")
BACKTICK_METHOD = re.compile(r"^\s*(?:public\s+|private\s+|internal\s+)?fun\s+`([^`]+)`\s*\(")

ASSERT_RE = re.compile(
    r"(?:(?<![\w.])(assert\w*|expect|should\w*|verify|require\.\w+|"
    r"Assert\.\w+|Assertions\.\w+|assertThat|t\.(?:Error|Fatal)\w*|"
    r"XCTAssert\w*)|(?:self|this)\.assert\w*|pytest\.raises|assertRaises\w*|"
    r"\.toThrow|\.rejects|\.should\b)\s*[\(\.\s]",
)
BRANCH_RE = re.compile(
    r"(?<![\w.])(if|else\s+if|elif|for|foreach|while|switch|case|when|try|catch|except|rescue)"
    r"(?![\w])",
)
# a trailing "?" ternary is branching too, but too noisy to chase in every language

IMPL_WORDS_RE = re.compile(
    r"(?<![\w])(mock|stub|spy|private|getter|setter|constructor|ctor|impl|internal|"
    r"calls?|invokes?|delegates?|sets?_?field|dao|repository_method)(?![\w])", re.IGNORECASE
)
VAGUE_RE = re.compile(
    r"^(test|case|scenario|happy\s?path|sad\s?path|smoke|basic|simple|works|ok|foo|bar|"
    r"it\s?works|main|misc|other|\d+)$", re.IGNORECASE
)


@dataclass
class TestCase:
    name: str          # human-readable, normalised
    raw: str           # as written
    line: int
    body: list         # list of source lines
    style: str


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    severity: str
    message: str
    context: str = ""

    def as_dict(self):
        return {"file": self.path, "line": self.line, "rule": self.rule,
                "severity": self.severity, "message": self.message,
                "context": self.context, "source": RULES[self.rule][2]}


# --- extraction -------------------------------------------------------------


def _indented_body(lines, start, indent) -> list:
    body = []
    for line in lines[start:]:
        if not line.strip():
            body.append(line)
            continue
        cur = len(line) - len(line.lstrip())
        if cur <= indent:
            break
        body.append(line)
    return body


def _brace_body(lines, start_idx) -> list:
    """Collect from the first '{' on/after start_idx until it closes."""
    depth = 0
    body = []
    started = False
    for line in lines[start_idx:]:
        stripped = re.sub(r'"[^"]*"|\'[^\']*\'|//.*$', "", line)
        for ch in stripped:
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
        body.append(line)
        if started and depth <= 0:
            break
    return body


def _closing(text: str, start: int) -> int:
    """Index just past the parenthesis that closes the one at `start`; -1 if it closes on a later line.

    Parentheses inside string literals and block comments do not count.
    """
    depth, quote, escaped, index = 0, "", False, start
    while index < len(text):
        ch = text[index]
        if quote:
            if escaped:
                escaped = False  # the character after a backslash is taken literally, a backslash included
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return -1
            index = end + 1
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return -1


LEADING_NOISE = re.compile(r"\s*(?:/\*.*?\*/|\])")
LEADING_ANNOTATION = re.compile(r"\s*@[\w.]+")


def _after_annotations(text: str) -> str:
    """What follows an annotation's arguments, and any further annotations and comments, on its line.

    `(name = "f(x)") /* note */ @Tag("fast") void m() {}` -> `void m() {}`. Empty if the line ends first.
    """
    rest = text
    while True:
        stripped = rest.lstrip()
        if stripped.startswith("("):
            end = _closing(stripped, 0)
            if end < 0:
                return ""  # the arguments continue on a later line
            rest = stripped[end:]
            continue
        noise = LEADING_NOISE.match(rest) or LEADING_ANNOTATION.match(rest)
        if not noise:
            return stripped
        rest = rest[noise.end():]


KOTLIN_EXPRESSION = re.compile(r"\s*(?::\s*[\w<>?,.\[\]\s]+?)?\s*=(?!=)")
JVM_NEXT_MEMBER = re.compile(r"\s*(?:@|\}|(?:public|private|internal|protected|override|suspend)\b|fun\b)")


def _jvm_body(declaration: str, following: list, name_end: int) -> list:
    """The lines of a JVM test's body, given its declaration line and the lines after it.

    `name_end` is where the method's name ends in `declaration`. The name and parameters are left
    out: a method named `shouldX(` is not an assertion. A Kotlin expression body, with or without
    a return type and whether it starts on this line or the next, is kept whole.
    """
    opened = declaration.find("(", name_end)
    end = _closing(declaration, opened) if opened >= 0 else -1
    after = declaration[end:] if end >= 0 else ""
    expression = KOTLIN_EXPRESSION.match(after)
    if expression:
        first, rest = after[expression.end():], list(following)
        if not first.strip():  # `fun shouldX() =` with the expression on the lines that follow
            first = rest.pop(0) if rest else ""
        if "{" in first:
            return _brace_body([first] + rest, 0)
        more = []
        for line in rest:  # a call chain may continue until a blank line or the next member
            if not line.strip() or JVM_NEXT_MEMBER.match(line):
                break
            more.append(line)
        return [first] + more
    body = _brace_body([after] + following, 0)
    head, brace, rest = body[0].partition("{")
    return [rest if brace else ""] + body[1:]


def _without_hash_comment(line: str) -> str:
    """`line` without a trailing `#` comment; a `#` inside a string literal is kept."""
    quote, escaped = "", False
    for index, ch in enumerate(line):
        if quote:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return line[:index]
    return line


def _python_body(lines: list, start: int, indent: int) -> list:
    """The body of the Python test declared at `lines[start]`, whose signature may span lines."""
    text, last = _without_hash_comment(lines[start]), start
    opened = text.find("(")
    while _closing(text, opened) < 0 and last + 1 < len(lines):
        last += 1
        text += "\n" + _without_hash_comment(lines[last])  # an apostrophe in a comment opens no string
    end = _closing(text, opened)
    inline = re.match(r"\s*(?:->[^:\n]+)?:[ \t]*(\S[^\n]*)?", text[end:]) if end >= 0 else None
    first = [inline.group(1)] if inline and inline.group(1) else []
    return first + _indented_body(lines, last + 1, indent)


def _end_body(lines, start, indent) -> list:
    """Ruby do...end / def...end by indentation."""
    return _indented_body(lines, start, indent)


def extract_tests(path: str, lines: list) -> list:
    ext = os.path.splitext(path)[1].lower()
    tests: list[TestCase] = []

    if ext == ".py":
        for i, line in enumerate(lines):
            m = PY_DEF.match(line)
            if m:
                body = _python_body(lines, i, len(m.group(1)))
                tests.append(TestCase(normalise(m.group(2)), m.group(2), i + 1, body, "python"))
        return tests

    if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
        for i, line in enumerate(lines):
            m = JS_IT.match(line)
            if m:
                body = _brace_body(lines, i)
                tests.append(TestCase(normalise(m.group(2)), m.group(2), i + 1, body, "js"))
        return tests

    if ext == ".go":
        for i, line in enumerate(lines):
            m = GO_FUNC.match(line)
            if m:
                body = _brace_body(lines, i)
                tests.append(TestCase(normalise(m.group(1)), m.group(1), i + 1, body, "go"))
        return tests

    if ext == ".rb":
        for i, line in enumerate(lines):
            m = RB_DEF.match(line)
            if m:
                indent = len(m.group(1))
                raw = m.group(2) or m.group(3)
                body = _end_body(lines, i + 1, indent)
                tests.append(TestCase(normalise(raw), raw, i + 1, body, "ruby"))
        return tests

    if ext in (".java", ".kt", ".cs"):
        pending = False
        for i, line in enumerate(lines):
            annotation = ANNOTATION.match(line)
            if annotation:
                pending = True
                # `@Test public void shouldX() {}`: the method shares the annotation's line.
                rest = _after_annotations(line[annotation.end():])
                if not JVM_METHOD.match(rest) and not BACKTICK_METHOD.match(rest):
                    continue
                line = rest
            if not pending or not line.strip():
                continue
            bt = BACKTICK_METHOD.match(line)
            if bt:
                body = _jvm_body(line, lines[i + 1:], bt.end(1))
                tests.append(TestCase(normalise(bt.group(1)), bt.group(1), i + 1, body, "jvm"))
                pending = False
                continue
            m = JVM_METHOD.match(line)
            if m and m.group(1) not in ("if", "for", "while", "switch", "return", "new"):
                body = _jvm_body(line, lines[i + 1:], m.end(1))
                tests.append(TestCase(normalise(m.group(1)), m.group(1), i + 1, body, "jvm"))
                pending = False
        return tests

    return tests


def normalise(raw: str) -> str:
    """test_should_reject_late_change / shouldRejectLateChange -> 'should reject late change'."""
    name = raw.strip()
    name = re.sub(r"^(test|it|Test)[_\s]*", "", name)
    name = re.sub(r"[_\-]+", " ", name)
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name.lower()


# --- checks -----------------------------------------------------------------


def check_file(path: str, max_lines: int, helper_re: Optional[re.Pattern] = None) -> list:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()

    out: list[Finding] = []

    def add(line, rule, message, context=""):
        out.append(Finding(path, line, rule, RULES[rule][0], message, context))

    for tc in extract_tests(path, lines):
        body_text = "\n".join(tc.body)
        code = re.sub(r"^\s*(#|//).*$", "", body_text, flags=re.MULTILINE)
        # string literals (incl. the test's own name in JS/Ruby declarations) are not code
        code = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`[^`\n]*`', '""', code)
        # With string contents gone, what follows a comment marker is a comment, not code.
        code = re.sub(r"#.*$" if tc.style in ("python", "ruby") else r"//.*$", "", code, flags=re.MULTILINE)

        if not tc.name.startswith("should"):
            add(tc.line, "not-should",
                f"'{tc.raw}' -> name it as a sentence about the subject: "
                f"should{tc.name and ' ' + tc.name or ' ...'}.", tc.raw)

        if VAGUE_RE.match(tc.name) or len(tc.name.split()) < 3:
            add(tc.line, "vague-name",
                f"'{tc.raw}' does not say what the code should do. "
                "Use the Test Docs form: <subject> should <observable behaviour>.", tc.raw)

        impl = IMPL_WORDS_RE.search(tc.name)
        if impl:
            add(tc.line, "tests-implementation",
                f"'{impl.group(0)}' in the name describes how the code works. "
                "Name the behaviour a caller can observe.", tc.raw)

        asserts = ASSERT_RE.findall(code)
        if helper_re:
            asserts = asserts + helper_re.findall(code)
        if not asserts:
            add(tc.line, "no-assertion",
                "No assertion found. A test with nothing to check cannot fail for the right reason.", tc.raw)
        elif len(asserts) > 1:
            add(tc.line, "multiple-assertions",
                f"{len(asserts)} assertions. Each test should have one reason to fail - "
                "split it, or assert on one composite value.", tc.raw)

        branch = BRANCH_RE.search(code)
        if branch:
            add(tc.line, "branching-test",
                f"'{branch.group(0)}' in the test body. A test's cyclomatic complexity should be 1 - "
                "branching means it is really several tests.", tc.raw)

        real = [line for line in tc.body
                if line.strip() and not line.strip().startswith(("#", "//"))]
        if len(real) > max_lines:
            add(tc.line, "long-test",
                f"{len(real)} lines. Long tests usually set up more than the behaviour needs.", tc.raw)

    return out


# --- driver -----------------------------------------------------------------


def collect_files(paths: Iterable[str]) -> list:
    found = []
    for p in paths:
        if not os.path.exists(p):
            raise FileNotFoundError(p)  # a path that was asked for and is not there is a hole in the gate
        if os.path.isfile(p):
            found.append(p)
            continue
        for root, dirs, files in os.walk(p):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            in_test_dir = bool(TEST_DIR_RE.search(root.replace(os.sep, "/")))
            for f in sorted(files):
                ext = os.path.splitext(f)[1].lower()
                if ext not in (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
                               ".java", ".kt", ".cs", ".go", ".rb"):
                    continue
                if TEST_FILE_RE.match(f) or in_test_dir:
                    found.append(os.path.join(root, f))
    return found


def render_text(findings, files, use_colour) -> str:
    def c(code, s):
        return f"{code}{s}{RESET}" if use_colour else s

    lines = []
    by_file = {}
    for f in findings:
        by_file.setdefault(f.path, []).append(f)
    for path in sorted(by_file):
        lines.append(c(BOLD, path))
        for f in sorted(by_file[path], key=lambda x: (x.line, SEVERITY_ORDER[x.severity])):
            lines.append(f"  {f.line:>4}  {c(COLOURS[f.severity], f.severity.ljust(5))}  {c(BOLD, f.rule)}")
            lines.append(f"        {f.message}")
            lines.append(c(DIM, f"        {RULES[f.rule][2]}"))
        lines.append("")

    counts = {ERROR: 0, WARN: 0, INFO: 0}
    for f in findings:
        counts[f.severity] += 1
    lines.append(c(BOLD, "Summary"))
    lines.append(f"  {len(files)} test file(s), {len(findings)} finding(s): "
                 f"{counts[ERROR]} error, {counts[WARN]} warn, {counts[INFO]} info")
    if not findings:
        lines.append("  Clean. Every test names a behaviour and has one reason to fail.")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tdd-lint",
                                 description="Check that tests read as specifications of behaviour.")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--strict", action="store_true", help="fail on warnings too")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--only", default="")
    ap.add_argument("--ignore", default="")
    ap.add_argument("--max-lines", type=int, default=25)
    ap.add_argument("--assert-helpers", default="",
                    help="comma-separated names of project assertion helpers, e.g. 'ok,expect_valid'")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--list-rules", action="store_true")
    args = ap.parse_args(argv)

    if args.list_rules:
        width = max(len(r) for r in RULES)
        for rule, (sev, desc, src) in sorted(RULES.items(), key=lambda kv: (SEVERITY_ORDER[kv[1][0]], kv[0])):
            print(f"{sev.ljust(5)}  {rule.ljust(width)}  {desc}   [{src}]")
        return 0

    try:
        files = collect_files(args.paths or ["."])
    except FileNotFoundError as exc:
        print(f"tdd-lint: no such path: {exc}", file=sys.stderr)
        return 2
    if not files:
        print("tdd-lint: no test files found", file=sys.stderr)
        return 2

    only = {r.strip() for r in args.only.split(",") if r.strip()}
    ignore = {r.strip() for r in args.ignore.split(",") if r.strip()}
    for name in only | ignore:
        if name not in RULES:
            print(f"tdd-lint: unknown rule '{name}' (see --list-rules)", file=sys.stderr)
            return 2

    helper_re = None
    helpers = [h.strip() for h in args.assert_helpers.split(",") if h.strip()]
    if helpers:
        helper_re = re.compile(r"(?<![\w.])(" + "|".join(re.escape(h) for h in helpers) + r")\s*\(")

    findings = []
    for path in files:
        try:
            findings.extend(check_file(path, args.max_lines, helper_re))
        except Exception as exc:
            # A file that could not be checked must not be reported as clean.
            print(f"tdd-lint: could not read {path}: {exc}", file=sys.stderr)
            return 2

    if only:
        findings = [f for f in findings if f.rule in only]
    if ignore:
        findings = [f for f in findings if f.rule not in ignore]

    if args.format == "json":
        print(json.dumps({"files": files, "findings": [f.as_dict() for f in findings]}, indent=2))
    else:
        print(render_text(findings, files, sys.stdout.isatty() and not args.no_color))

    limit = SEVERITY_ORDER[WARN if args.strict else ERROR]
    return 1 if any(SEVERITY_ORDER[f.severity] <= limit for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
