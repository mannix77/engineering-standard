#!/usr/bin/env python3
"""bdd-lint - check Gherkin feature files against the BRIEF principles.

Rules are drawn from:
  - "The BDD Books: Formulation" (Rose & Nagy) - BRIEF + the formulation smells list
  - "The BDD Books: Discovery" (Nagy & Rose) - rules/examples, context-action-outcome
  - Dave Farley, "Implement BDD Best Practices" - focus on WHAT not HOW, be strict

No third-party dependencies. Python 3.8+.

Usage:
    bdd_lint.py [PATH ...] [options]

    PATH        feature file or directory (default: current directory)

Options:
    --strict            exit non-zero on warnings as well as errors
    --pedantic          exit non-zero on info findings too
    --format {text,json}
    --only RULE[,RULE]  report only these rules
    --ignore RULE[,RULE] suppress these rules
    --max-steps N       step budget per scenario (default 5)
    --no-summary        suppress the trailing summary
    --list-rules        print the rule catalogue and exit
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Iterable, Optional

ERROR, WARN, INFO = "error", "warn", "info"

RULES = {
    # id: (severity, one-line description, source)
    "missing-feature-name": (ERROR, "Feature has no name", "Formulation 3.4"),
    "missing-action": (ERROR, "Scenario has no When step - no action to trigger the behaviour", "Discovery 3.1"),
    "missing-outcome": (ERROR, "Scenario has no Then step - nothing is being specified", "Discovery 3.1"),
    "step-order": (ERROR, "Steps are not in Given -> When -> Then order", "Discovery 3.1"),
    "multiple-when": (ERROR, "More than one action in a scenario", "Formulation 3.9"),
    "or-conjunction": (ERROR, "'or' in step text makes the example non-deterministic", "Formulation 3.11"),
    "duplicate-scenario-name": (ERROR, "Two scenarios in this file share a name", "Formulation 3.6"),
    "long-scenario": (WARN, "Scenario is longer than the step budget", "Formulation 2.2 (Brief)"),
    "too-many-givens": (WARN, "Too many context steps - is all of it essential?", "Formulation 3.8"),
    "multiple-then": (WARN, "Multiple outcomes - are they really one rule?", "Formulation 3.10"),
    "given-is-action": (WARN, "Given step describes an action, not a state", "Formulation 3.9"),
    "ui-mechanics": (WARN, "Step describes HOW the user interacts, not WHAT they want", "Farley, Mistake #1"),
    "first-person": (WARN, "Use of 'I'/'my' - name the persona instead", "Formulation 4.5"),
    "technical-term": (WARN, "Solution-domain term leaking into the specification", "Formulation 2.5"),
    "non-descriptive-name": (WARN, "Scenario name does not reveal intent", "Formulation 2.3"),
    "and-in-step": (WARN, "'and' inside a step - consider splitting or abstracting", "Formulation 3.11"),
    "long-step": (WARN, "Step is too long to read comfortably", "Formulation 2.2 (Brief)"),
    "large-examples-table": (WARN, "Examples table has too many rows to review", "Formulation 3.13"),
    "background-misuse": (WARN, "Background is being used as a programming construct", "Formulation 4.8"),
    "feature-per-story": (WARN, "Feature file looks named after a story/ticket", "Formulation 5.1"),
    "too-many-tags": (WARN, "Tag soup - tags are documentation too", "Formulation 5.5"),
    "rule-without-scenario": (WARN, "Rule is not illustrated by any example", "Discovery 3.5"),
    "pointless-outline": (WARN, "Scenario Outline with fewer than 2 example rows", "Formulation 3.13"),
    "journey-mixed": (WARN, "Journey scenario in a file with illustrative scenarios", "Formulation 5.6"),
    "missing-rule": (INFO, "No Rule: in this file - what requirement do these illustrate?", "Discovery 3.5"),
    "no-description-column": (INFO, "Examples table has no description column", "Formulation 3.13"),
    "misaligned-table": (INFO, "Table columns are not aligned", "Formulation 3.14"),
    "comment-heavy": (INFO, "Regular use of comments - say it in the scenario instead", "Formulation 4.10"),
    "missing-feature-description": (INFO, "Feature has no description saying what it covers", "Formulation 3.4"),
}

STEP_KEYWORDS = ("Given", "When", "Then", "And", "But", "*")

BLOCK_RE = re.compile(
    r"^(Feature|Rule|Background|Scenario Outline|Scenario Template|Scenario|Example|Examples|Scenarios)\s*:\s*(.*)$"
)
STEP_RE = re.compile(r"^(Given|When|Then|And|But|\*)\s+(.*)$")

# --- vocabulary -------------------------------------------------------------

UI_PATTERNS = [
    r"\bclicks?\b", r"\bclicking\b", r"\btaps?\b", r"\bpress(?:es|ed|ing)?\b",
    r"\bbuttons?\b", r"\bhyperlinks?\b", r"\bcheckbox(?:es)?\b", r"\bradio button\b",
    r"\bdrop-?downs?\b", r"\btext ?(?:box|field)\b", r"\binput field\b", r"\btext area\b",
    r"\bfills? in\b", r"\btypes? in\b", r"\bselects? .* from\b", r"\bscrolls?\b",
    r"\bhovers?\b", r"\bpop-?ups?\b", r"\bmodals?\b", r"\bnav ?bar\b", r"\btool ?bar\b",
    r"\bmenu items?\b", r"\bsidebar\b", r"\bwidgets?\b", r"\bspinners?\b",
    r"\bnavigates? to\b", r"\bgoes to\b", r"\bopens? the .*(page|screen|tab|window)\b",
    r"\b(?:the )?(?:login|home|landing|checkout|tracking) page\b",
    r"\bon the .* (?:page|screen|form|tab)\b", r"\bhttps?://", r"\bURL\b",
]
UI_RE = re.compile("|".join(UI_PATTERNS), re.IGNORECASE)

TECH_PATTERNS = [
    r"\bAPI\b", r"\bendpoints?\b", r"\bHTTP\b", r"\b(?:200|201|400|401|403|404|409|500)\b",
    r"\bJSON\b", r"\bXML\b", r"\bSQL\b", r"\bdatabase\b", r"\bdb\b", r"\btables?\s+row\b",
    r"\bcache[ds]?\b", r"\bredis\b", r"\bqueue[ds]?\b", r"\bDTO\b", r"\bstack trace\b",
    r"\bXPath\b", r"\bCSS selector\b", r"\bDOM\b", r"\belement\b", r"\bcookie\b",
    r"\bsession id\b", r"\bUUID\b", r"\bregex\b", r"\bnull\b", r"\bexceptions?\b",
    r"\bstatus code\b", r"\bpayload\b", r"\bmicroservices?\b", r"\bconfig(?:uration)? file\b",
]
TECH_RE = re.compile("|".join(TECH_PATTERNS), re.IGNORECASE)

# "BasketItemCount", "delivery_instructions", "btnSubmit" inside quotes
IDENTIFIER_RE = re.compile(r'"([A-Za-z]+(?:_[A-Za-z]+)+|[a-z]+(?:[A-Z][a-z0-9]*)+|[A-Z][a-z0-9]*(?:[A-Z][a-z0-9]*)+)"')

ACTION_VERB_RE = re.compile(
    r"\b(clicks?|presses|selects?|enters?|types?|submits?|navigates?|opens?|goes|logs? in|"
    r"logs? out|adds?|chooses?|uploads?|sends?|fills?|creates?|deletes?|updates?|places?|"
    r"cancels?|confirms?|requests?|searches|pays?|provides?|changes?)\b",
    re.IGNORECASE,
)
# perfect / stative constructions are legitimate context
STATIVE_RE = re.compile(r"\b(has|have|had|'ve|is|are|was|were|been|being)\b", re.IGNORECASE)

FIRST_PERSON_RE = re.compile(r"(?<![\w'])(I|I'm|I've|I'd|I'll|my|My|me)(?![\w'])")

VAGUE_NAME_RE = re.compile(
    r"^\s*(test\b|scenario\b|tc[\s_-]?\d|case\s*\d|check\b|verify\b|validate\b|"
    r"happy path$|sad path$|smoke\b|regression\b|new scenario$|untitled)",
    re.IGNORECASE,
)

STORY_FILENAME_RE = re.compile(
    r"(^|[_\-/])(story|us|jira|ticket|task|issue|sprint|epic)[_\-]?\d+|^[A-Z]{2,}-\d+", re.IGNORECASE
)

DESCRIPTION_COLUMN_RE = re.compile(r"^\s*(description|example|case|name|scenario|situation)\s*$", re.IGNORECASE)


# --- model ------------------------------------------------------------------


@dataclass
class Step:
    keyword: str          # as written (Given/And/*/...)
    effective: str        # resolved to Given/When/Then
    text: str
    line: int
    table: list = field(default_factory=list)   # list of (line, [cells])


@dataclass
class Scenario:
    keyword: str          # Scenario | Scenario Outline
    name: str
    line: int
    tags: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    examples: list = field(default_factory=list)   # list of dicts: {line, header, rows}
    rule: Optional[str] = None
    inherited: list = field(default_factory=list)   # tags on the Feature and the Rule it sits under


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    severity: str
    message: str
    context: str = ""

    def as_dict(self):
        return {
            "file": self.path, "line": self.line, "rule": self.rule,
            "severity": self.severity, "message": self.message, "context": self.context,
            "source": RULES[self.rule][2],
        }


# --- parsing ----------------------------------------------------------------


def parse_feature(path: str, text: str):
    """Very small Gherkin reader. Returns (feature, scenarios, stats)."""
    feature = {"name": None, "line": 0, "description": [], "tags": []}
    scenarios: list[Scenario] = []
    stats = {"comments": 0, "backgrounds": []}

    pending_tags: list[str] = []
    rule_tags: list[str] = []
    current: Optional[Scenario] = None
    current_step: Optional[Step] = None
    current_examples: Optional[dict] = None
    current_rule: Optional[str] = None
    in_background = False
    background: Optional[Scenario] = None
    in_docstring = False
    docstring_marker = ""
    seen_block = False

    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()

        if in_docstring:
            if line.startswith(docstring_marker):
                in_docstring = False
            continue
        if line.startswith('"""') or line.startswith("```"):
            in_docstring = True
            docstring_marker = line[:3]
            continue

        if not line:
            continue

        if line.startswith("#"):
            stats["comments"] += 1
            continue

        if line.startswith("@"):
            pending_tags.extend(t for t in line.split() if t.startswith("@"))
            continue

        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if current_examples is not None:
                if current_examples["header"] is None:
                    current_examples["header"] = cells
                    current_examples["header_line"] = idx
                else:
                    current_examples["rows"].append((idx, cells))
                current_examples["raw"].append((idx, raw.rstrip()))
            elif current_step is not None:
                current_step.table.append((idx, cells, raw.rstrip()))
            continue

        block = BLOCK_RE.match(line)
        if block:
            keyword, name = block.group(1), block.group(2).strip()
            current_step = None

            if keyword == "Feature":
                feature["name"] = name
                feature["line"] = idx
                feature["tags"] = pending_tags[:]
                pending_tags = []
                seen_block = True
                current_examples = None
                continue

            if keyword == "Rule":
                current_rule = name
                current_examples = None
                rule_tags = pending_tags[:]
                pending_tags = []
                seen_block = True
                # record the rule position so we can report unillustrated rules
                scenarios.append(Scenario(keyword="Rule", name=name, line=idx, rule=name))
                continue

            if keyword == "Background":
                background = Scenario(keyword="Background", name=name, line=idx, rule=current_rule)
                stats["backgrounds"].append(background)
                current = background
                in_background = True
                current_examples = None
                pending_tags = []
                seen_block = True
                continue

            if keyword in ("Examples", "Scenarios"):
                current_examples = {"line": idx, "header": None, "header_line": idx,
                                    "rows": [], "raw": [], "tags": pending_tags[:]}
                if current is not None:
                    current.examples.append(current_examples)
                pending_tags = []
                continue

            # Scenario / Scenario Outline / Example
            kw = "Scenario Outline" if keyword in ("Scenario Outline", "Scenario Template") else "Scenario"
            current = Scenario(keyword=kw, name=name, line=idx, tags=pending_tags[:], rule=current_rule,
                               inherited=list(feature.get("tags") or []) + rule_tags)
            scenarios.append(current)
            pending_tags = []
            in_background = False
            current_examples = None
            seen_block = True
            continue

        step = STEP_RE.match(line)
        if step and current is not None:
            kw, body = step.group(1), step.group(2).strip()
            if kw in ("And", "But", "*"):
                prev = current.steps[-1].effective if current.steps else "Given"
                effective = prev
            else:
                effective = kw
            current_step = Step(keyword=kw, effective=effective, text=body, line=idx)
            current.steps.append(current_step)
            current_examples = None
            continue

        # free text before the first scenario == feature description
        if seen_block and current is None:
            feature["description"].append(line)

    return feature, scenarios, stats


# --- checks -----------------------------------------------------------------


def check_file(path: str, max_steps: int) -> list[Finding]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()

    feature, blocks, stats = parse_feature(path, text)
    out: list[Finding] = []

    def add(line, rule, message, context=""):
        out.append(Finding(path, line, rule, RULES[rule][0], message, context))

    scenarios = [b for b in blocks if b.keyword in ("Scenario", "Scenario Outline")]
    rules = [b for b in blocks if b.keyword == "Rule"]

    # ---- file level
    if not feature["name"]:
        add(feature["line"] or 1, "missing-feature-name",
            "No `Feature:` name. Name the capability this file documents.")
    if not feature["description"]:
        add(feature["line"] or 1, "missing-feature-description",
            "Add a short description under `Feature:` saying what is (and is not) covered.")
    if not rules:
        add(feature["line"] or 1, "missing-rule",
            "No `Rule:` blocks. Examples illustrate rules - record the rule as well as the example.")
    if STORY_FILENAME_RE.search(os.path.basename(path)):
        add(1, "feature-per-story",
            f"'{os.path.basename(path)}' looks named after a story. "
            "Organise feature files by coherent functionality, not by delivery order.")
    if stats["comments"] > max(2, len(scenarios)):
        add(1, "comment-heavy",
            f"{stats['comments']} comments in this file. If it needs explaining, "
            "rewrite the scenario or use the Feature description.")

    seen_names: dict[str, int] = {}
    for sc in scenarios:
        key = sc.name.strip().lower()
        if key in seen_names:
            add(sc.line, "duplicate-scenario-name",
                f"'{sc.name}' also appears at line {seen_names[key]}.")
        else:
            seen_names[key] = sc.line

    # ---- rules with no examples
    rule_lines = [(r.line, r.name) for r in rules]
    for i, (rline, rname) in enumerate(rule_lines):
        upper = rule_lines[i + 1][0] if i + 1 < len(rule_lines) else float("inf")
        if not any(rline < s.line < upper for s in scenarios):
            add(rline, "rule-without-scenario",
                f"Rule '{rname}' has no example under it. A rule without an example is open to interpretation.")

    # ---- backgrounds
    for bg in stats["backgrounds"]:
        non_given = [s for s in bg.steps if s.effective != "Given"]
        if non_given:
            add(non_given[0].line, "background-misuse",
                "Background contains a When/Then. Background sets shared context only.")
        elif len(bg.steps) > 2:
            add(bg.line, "background-misuse",
                f"Background has {len(bg.steps)} steps. Keep it to shared, essential context "
                "or readers will skip it.")
        for step in bg.steps:  # a background step is read with every scenario: the same wording rules apply
            _check_step(bg, step, add)

    # ---- journeys belong in their own feature files (Formulation 5.6)
    def _is_journey(s):
        return (any(t.lower() in ("@journey", "@e2e", "@smoke") for t in s.tags + s.inherited)
                or (bool(s.steps) and all(st.keyword == "*" for st in s.steps)))

    journeys = [s for s in scenarios if _is_journey(s)]
    if journeys and len(journeys) < len(scenarios):
        add(journeys[0].line, "journey-mixed",
            "Journey scenarios document flows, illustrative scenarios document rules - "
            "give journeys their own feature file.")

    # ---- scenarios
    for sc in scenarios:
        _check_scenario(sc, add, max_steps)

    return out


def _check_scenario(sc: Scenario, add, max_steps: int) -> None:
    givens = [s for s in sc.steps if s.effective == "Given"]
    whens = [s for s in sc.steps if s.effective == "When"]
    thens = [s for s in sc.steps if s.effective == "Then"]
    explicit_when = [s for s in sc.steps if s.keyword == "When"]

    # A tag on the Feature or the Rule applies to every scenario under it.
    applicable = [t.lower() for t in sc.tags + sc.inherited]
    is_journey = any(t in ("@journey", "@e2e", "@smoke") for t in applicable)
    is_manual = "@manual" in applicable
    star_only = bool(sc.steps) and all(s.keyword == "*" for s in sc.steps)

    # name (journeys are named after flows, not rules - only require a name)
    if not sc.name:
        add(sc.line, "non-descriptive-name", "Scenario has no name.")
    elif not (is_journey or star_only) and (VAGUE_NAME_RE.match(sc.name) or len(sc.name.split()) < 3):
        add(sc.line, "non-descriptive-name",
            f"'{sc.name}' does not say which behaviour is being illustrated. "
            "Name it after the intent, e.g. 'Customer chooses to pay on collection'.")

    if len(sc.tags) > 3:
        add(sc.line, "too-many-tags",
            f"{len(sc.tags)} tags on this scenario. Tags are read as documentation - keep them few and meaningful.")

    # journey scenarios are deliberately exempt from shape checks
    if is_journey or star_only:
        if len(sc.steps) > 12:
            add(sc.line, "long-scenario",
                f"Journey scenario has {len(sc.steps)} steps. Even journeys should stay skim-readable.")
        return

    # shape
    if not whens and not is_manual:
        add(sc.line, "missing-action",
            "No `When`. Every example needs the action that triggers the behaviour.")
    if not thens:
        add(sc.line, "missing-outcome",
            "No `Then`. Without an outcome this specifies nothing.")

    if len(explicit_when) > 1:
        add(explicit_when[1].line, "multiple-when",
            "A second action. One scenario, one action - move the earlier one into the context, "
            "or split the scenario.")
    elif len(whens) > 1:
        add(whens[1].line, "multiple-when",
            "`And` after `When` is a second action. Either it is context (`Given`), "
            "or you have not found the abstraction that names the single action yet.")

    order = [s.effective for s in sc.steps]
    rank = {"Given": 0, "When": 1, "Then": 2}
    for prev, cur in zip(sc.steps, sc.steps[1:]):
        if rank[cur.effective] < rank[prev.effective]:
            add(cur.line, "step-order",
                f"`{cur.keyword}` ({cur.effective}) after a {prev.effective}. "
                "Examples read context -> action -> outcome.")
            break

    if len(sc.steps) > max_steps:
        add(sc.line, "long-scenario",
            f"{len(sc.steps)} steps (budget {max_steps}). Long scenarios hide the requirement "
            "and nobody reviews them.")

    if len(givens) > 2:
        add(givens[2].line, "too-many-givens",
            f"{len(givens)} context steps. For each one ask: does the logic of this rule "
            "need this information? If not, delete it.")

    if len(thens) > 2:
        add(thens[2].line, "multiple-then",
            f"{len(thens)} outcomes. Tightly-coupled outcomes are fine; otherwise these are "
            "different rules and want separate scenarios.")

    # step text
    for step in sc.steps:
        _check_step(sc, step, add)

    # examples tables: an outline earns its keep by its rows in all, however many tables hold them
    total_rows = sum(len(ex.get("rows") or []) for ex in sc.examples)
    for number, ex in enumerate(sc.examples):
        _check_examples(sc, ex, add, total_rows, first=number == 0)


def _check_step(sc: Scenario, step: Step, add) -> None:
    text = step.text
    lowered = f" {text.lower()} "

    if re.search(r"\bor\b", text, re.IGNORECASE):
        add(step.line, "or-conjunction",
            "'or' makes the example non-deterministic. Split into one scenario per branch.", text)

    if re.search(r"\band\b", text, re.IGNORECASE):
        add(step.line, "and-in-step",
            f"'and' inside a {step.effective}. In a When it is usually hidden context or a missing "
            "abstraction; in a Then, usually two rules.", text)

    if len(text) > 100:
        add(step.line, "long-step", f"{len(text)} characters. Break it up or find a better abstraction.", text)

    m = UI_RE.search(text)
    if m:
        add(step.line, "ui-mechanics",
            f"'{m.group(0)}' describes how the user works the interface. Specify what they want to "
            "achieve - the specification should survive a redesign.", text)

    m = TECH_RE.search(text)
    if m:
        add(step.line, "technical-term",
            f"'{m.group(0)}' is solution-domain vocabulary. Use the business term for the concept underneath.", text)

    m = IDENTIFIER_RE.search(text)
    if m:
        add(step.line, "technical-term",
            f'"{m.group(1)}" looks like a code identifier. Name the business concept it displays.', text)

    m = FIRST_PERSON_RE.search(text)
    if m:
        add(step.line, "first-person",
            f"'{m.group(0)}' - who is this? Name the persona ('the customer', 'Peter') so the reader "
            "knows whose behaviour this is.", text)

    if step.effective == "Given":
        verb = ACTION_VERB_RE.search(text)
        if verb and not STATIVE_RE.search(text):
            add(step.line, "given-is-action",
                f"'{verb.group(0)}' is an action. A Given declares the state the system is in, "
                "not how it got there.", text)

    if step.table:
        if len(step.table) > 9:
            add(step.line, "large-examples-table",
                f"Data table of {len(step.table) - 1} rows. Large tables stop being read - "
                "keep only the data the rule depends on.")
        _check_alignment([(line, raw) for line, _cells, raw in step.table], add)


def _check_examples(sc: Scenario, ex: dict, add, total_rows: int, first: bool) -> None:
    header = ex.get("header") or []
    rows = ex.get("rows") or []

    if len(rows) > 6:
        add(ex["line"], "large-examples-table",
            f"{len(rows)} example rows. Keep only the rows that reveal something; the rest belong in unit tests.")
    elif total_rows < 2 and first and sc.keyword == "Scenario Outline":
        add(ex["line"], "pointless-outline",
            f"Outline with {total_rows} example row(s). The indirection of <placeholders> "
            "is not earning its keep - write it as a plain scenario.")

    if header and not any(DESCRIPTION_COLUMN_RE.match(h) for h in header):
        add(ex.get("header_line", ex["line"]), "no-description-column",
            "No description column. A leading 'description' column says why each row is interesting.")

    _check_alignment(ex.get("raw") or [], add)


def _check_alignment(raw_rows, add) -> None:
    """Report a table whose pipes do not line up (Formulation 3.14)."""
    if len(raw_rows) < 2:
        return
    positions = {tuple(i for i, ch in enumerate(raw) if ch == "|") for _line, raw in raw_rows}
    if len(positions) > 1:
        add(raw_rows[0][0], "misaligned-table",
            "Table pipes are not aligned. Aligned columns are the difference between a table "
            "you read and one you skip.")


# --- reporting --------------------------------------------------------------

SEVERITY_ORDER = {ERROR: 0, WARN: 1, INFO: 2}
COLOURS = {ERROR: "\033[31m", WARN: "\033[33m", INFO: "\033[36m"}
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"


def collect_files(paths: Iterable[str]) -> list[str]:
    found: list[str] = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in
                           {".git", "node_modules", "venv", ".venv", "__pycache__", "target", "build", "dist"}]
                for f in sorted(files):
                    if f.endswith(".feature"):
                        found.append(os.path.join(root, f))
        elif os.path.isfile(p):
            found.append(p)
        else:
            raise FileNotFoundError(p)  # a path that was asked for and is not there is a hole in the gate
    return found


def render_text(findings: list[Finding], files: list[str], show_summary: bool, use_colour: bool) -> str:
    def c(code, s):
        return f"{code}{s}{RESET}" if use_colour else s

    lines: list[str] = []
    by_file: dict[str, list[Finding]] = {}
    for f in findings:
        by_file.setdefault(f.path, []).append(f)

    for path in sorted(by_file):
        lines.append(c(BOLD, path))
        for f in sorted(by_file[path], key=lambda x: (x.line, SEVERITY_ORDER[x.severity])):
            head = f"  {f.line:>4}  {c(COLOURS[f.severity], f.severity.ljust(5))}  {c(BOLD, f.rule)}"
            lines.append(head)
            lines.append(f"        {f.message}")
            if f.context:
                lines.append(c(DIM, f"        > {f.context[:110]}"))
            lines.append(c(DIM, f"        {RULES[f.rule][2]}"))
        lines.append("")

    if show_summary:
        counts = {ERROR: 0, WARN: 0, INFO: 0}
        per_rule: dict[str, int] = {}
        for f in findings:
            counts[f.severity] += 1
            per_rule[f.rule] = per_rule.get(f.rule, 0) + 1
        lines.append(c(BOLD, "Summary"))
        lines.append(f"  {len(files)} feature file(s), {len(findings)} finding(s): "
                     f"{counts[ERROR]} error, {counts[WARN]} warn, {counts[INFO]} info")
        if per_rule:
            lines.append("")
            for rule, n in sorted(per_rule.items(), key=lambda kv: (-kv[1], kv[0])):
                lines.append(f"  {n:>3}  {c(COLOURS[RULES[rule][0]], rule)}")
        if not findings:
            lines.append("  Clean. Now go and check a human can read them.")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bdd-lint", add_help=True,
                                 description="Check Gherkin feature files against the BRIEF principles.")
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--strict", action="store_true", help="fail on warnings too")
    ap.add_argument("--pedantic", action="store_true", help="fail on info findings too")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--only", default="")
    ap.add_argument("--ignore", default="")
    ap.add_argument("--max-steps", type=int, default=5)
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--list-rules", action="store_true")
    args = ap.parse_args(argv)

    if args.list_rules:
        width = max(len(r) for r in RULES)
        for rule, (sev, desc, src) in sorted(RULES.items(), key=lambda kv: (SEVERITY_ORDER[kv[1][0]], kv[0])):
            print(f"{sev.ljust(5)}  {rule.ljust(width)}  {desc}   [{src}]")
        return 0

    paths = args.paths or ["."]
    try:
        files = collect_files(paths)
    except FileNotFoundError as exc:
        print(f"bdd-lint: no such path: {exc}", file=sys.stderr)
        return 2
    if not files:
        print("bdd-lint: no .feature files found", file=sys.stderr)
        return 2

    only = {r.strip() for r in args.only.split(",") if r.strip()}
    ignore = {r.strip() for r in args.ignore.split(",") if r.strip()}
    for name in only | ignore:
        if name not in RULES:
            print(f"bdd-lint: unknown rule '{name}' (see --list-rules)", file=sys.stderr)
            return 2

    findings: list[Finding] = []
    for path in files:
        try:
            findings.extend(check_file(path, args.max_steps))
        except Exception as exc:
            # A file that could not be checked must not be reported as clean.
            print(f"bdd-lint: could not read {path}: {exc}", file=sys.stderr)
            return 2

    if only:
        findings = [f for f in findings if f.rule in only]
    if ignore:
        findings = [f for f in findings if f.rule not in ignore]

    if args.format == "json":
        print(json.dumps({"files": files, "findings": [f.as_dict() for f in findings]}, indent=2))
    else:
        use_colour = sys.stdout.isatty() and not args.no_color
        print(render_text(findings, files, not args.no_summary, use_colour))

    threshold = INFO if args.pedantic else (WARN if args.strict else ERROR)
    limit = SEVERITY_ORDER[threshold]
    return 1 if any(SEVERITY_ORDER[f.severity] <= limit for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
