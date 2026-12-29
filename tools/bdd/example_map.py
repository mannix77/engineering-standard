#!/usr/bin/env python3
"""example-map - capture a Discovery-phase example map and turn it into Gherkin skeletons.

The map format is plain Markdown, mirroring Example Mapping's four card colours
(Discovery, ch.2): yellow = story, blue = rules, green = examples, red = questions.

    # Story: <in order to / as a / I want>          (yellow card)

    ## Rule: <abstract statement of one behaviour>   (blue card)
    - Example: The one where <situation>             (green card)
      - Context: <state of the system before>
      - Action:  <the event that triggers the behaviour>
      - Outcome: <observable result>
    - Example: The one where ...

    ## Rule: ...

    ## Questions                                     (red cards)
    - <unanswered question> (owner: <name>)

Commands:
    example_map.py new  <story-slug> [-o DIR]     write a template map to work from
    example_map.py check <map.md>                 lint the map (rules w/o examples, etc.)
    example_map.py formulate <map.md> [-o DIR]    emit .feature skeleton(s) from the map

No third-party dependencies. Python 3.8+.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field

STORY_RE = re.compile(r"^#\s*Story\s*:(.*)$", re.IGNORECASE)
RULE_RE = re.compile(r"^##\s*Rule\s*:(.*)$", re.IGNORECASE)
QUESTIONS_RE = re.compile(r"^##\s*Questions\s*$", re.IGNORECASE)
EXAMPLE_RE = re.compile(r"^[-*]\s*Example\s*:(.*)$", re.IGNORECASE)
PART_RE = re.compile(r"^\s+[-*]\s*(Context|Action|Outcome)\s*:(.*)$", re.IGNORECASE)
BULLET_RE = re.compile(r"^[-*]\s+(.+)$")

TEMPLATE = """# Story: In order to {benefit}, as a {actor}, I want {capability}

<!--
Example Mapping in 4 colours (Discovery, ch.2):
  yellow = this story          blue  = ## Rule: headings
  green  = - Example: bullets  red   = ## Questions bullets
Keep the workshop under 30 minutes. If a rule attracts no examples, you don't
understand it yet. If a question blocks discussion, write it down and move on.
Name examples "The one where ..." - it forces a single concrete situation.
-->

## Rule: <one abstract statement of behaviour - an acceptance criterion>
- Example: The one where <typical situation - the happy path>
  - Context: <state of the system before - concrete: names, amounts, dates>
  - Action:  <the single event that triggers the behaviour>
  - Outcome: <the observable result - something you could actually check>
- Example: The one where <the counter-example - same rule from the other side>
  - Context: <...>
  - Action:  <...>
  - Outcome: <...>

## Rule: <second rule>
- Example: The one where <...>
  - Context: <...>
  - Action:  <...>
  - Outcome: <...>

## Questions
- <anything nobody in the room could answer> (owner: <who will find out>)
"""


@dataclass
class Example:
    title: str
    line: int
    context: list = field(default_factory=list)
    action: list = field(default_factory=list)
    outcome: list = field(default_factory=list)


@dataclass
class Rule:
    text: str
    line: int
    examples: list = field(default_factory=list)


@dataclass
class ExampleMap:
    story: str = ""
    story_line: int = 0
    rules: list = field(default_factory=list)
    questions: list = field(default_factory=list)


def parse_map(path: str) -> ExampleMap:
    emap = ExampleMap()
    rule = None
    example = None
    in_questions = False
    in_comment = False

    with open(path, "r", encoding="utf-8") as fh:
        for idx, raw in enumerate(fh, start=1):
            line = raw.rstrip("\n")
            if "<!--" in line:
                in_comment = "-->" not in line
                continue
            if in_comment:
                if "-->" in line:
                    in_comment = False
                continue

            m = STORY_RE.match(line)
            if m:
                emap.story, emap.story_line = m.group(1).strip(), idx
                in_questions = False
                continue
            m = RULE_RE.match(line)
            if m:
                rule = Rule(m.group(1).strip(), idx)
                emap.rules.append(rule)
                example = None
                in_questions = False
                continue
            if QUESTIONS_RE.match(line):
                in_questions = True
                rule, example = None, None
                continue
            m = EXAMPLE_RE.match(line)
            if m and rule is not None and not in_questions:
                example = Example(m.group(1).strip(), idx)
                rule.examples.append(example)
                continue
            m = PART_RE.match(line)
            if m and example is not None:
                if m.group(2).strip():  # a part with nothing after the colon is a missing part
                    getattr(example, m.group(1).lower()).append(m.group(2).strip())
                continue
            m = BULLET_RE.match(line)
            if m and in_questions:
                emap.questions.append((m.group(1).strip(), idx))
    return emap


PLACEHOLDER_RE = re.compile(r"<[^>]*>|\.\.\.|\bTBD\b|\bTODO\b", re.IGNORECASE)


def check_map(path: str) -> int:
    emap = parse_map(path)
    problems: list[tuple[int, str, str]] = []

    def add(line, sev, msg):
        problems.append((line, sev, msg))

    if not emap.story:
        add(1, "error", "No `# Story:` heading. The map exists to explore one story.")
    elif PLACEHOLDER_RE.search(emap.story):
        add(emap.story_line, "warn", "Story still contains template placeholders.")

    if not emap.rules:
        add(1, "error", "No `## Rule:` headings. Rules are the requirement; examples only illustrate them.")

    for rule in emap.rules:
        if not rule.text:
            add(rule.line, "error", "Rule has no text. Say what the rule is.")
        if PLACEHOLDER_RE.search(rule.text):
            add(rule.line, "warn", f"Rule still contains placeholders: '{rule.text[:60]}'")
        if not rule.examples:
            add(rule.line, "error",
                f"Rule '{rule.text[:60]}' has no examples. A rule nobody can illustrate is not understood.")
        elif len(rule.examples) == 1:
            add(rule.line, "info",
                f"Rule '{rule.text[:60]}' has one example. Is there a counter-example "
                "(the other side of the boundary)?")
        for ex in rule.examples:
            if not ex.title:
                add(ex.line, "error", "Example has no title. Name it: 'The one where ...'.")
            missing = [p for p in ("context", "action", "outcome") if not getattr(ex, p)]
            # a fully-implicit context is legitimate (Formulation 4.11); action/outcome are not
            missing = [m for m in missing if m != "context"]
            if missing:
                add(ex.line, "error", f"Example '{ex.title[:50]}' is missing: {', '.join(missing)}.")
            for part in ("context", "action", "outcome"):
                for entry in getattr(ex, part):
                    if PLACEHOLDER_RE.search(entry):
                        add(ex.line, "warn", f"Example '{ex.title[:40]}' has placeholder {part}.")
                        break
            if len(ex.action) > 1:
                add(ex.line, "warn",
                    f"Example '{ex.title[:50]}' has {len(ex.action)} actions. One example, one action - "
                    "the extra action is probably context.")

    for q, line in emap.questions:
        if "owner:" not in q.lower():
            add(line, "warn", f"Question has no owner - who will get it answered? '{q[:60]}'")

    sev_rank = {"error": 0, "warn": 1, "info": 2}
    for line, sev, msg in sorted(problems, key=lambda p: (p[0], sev_rank[p[1]])):
        print(f"{path}:{line}: {sev}: {msg}")

    n_examples = sum(len(r.examples) for r in emap.rules)
    print(f"\n{path}: {len(emap.rules)} rule(s), {n_examples} example(s), "
          f"{len(emap.questions)} open question(s), {len(problems)} finding(s)")
    if emap.questions:
        print("Open questions block formulation - answer them before writing scenarios:")
        for q, _line in emap.questions:
            print(f"  - {q}")
    return 1 if any(sev == "error" for _l, sev, _m in problems) else 0


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:60] or "feature"


def to_step_lines(parts: list, keyword: str) -> list:
    lines = []
    for i, part in enumerate(parts):
        kw = keyword if i == 0 else "And"
        lines.append(f"    {kw} {part}")
    return lines


def scenario_name(title: str) -> str:
    """'The one where the order has been picked up' -> 'Order has been picked up'."""
    name = re.sub(r"^the one where\s+", "", title.strip(), flags=re.IGNORECASE)
    name = re.sub(r"^the\s+", "", name)
    return (name[:1].upper() + name[1:]) if name else title


def formulate(path: str, outdir: str, force: bool = False) -> int:
    emap = parse_map(path)
    if not emap.rules:
        print(f"example-map: no rules in {path}; nothing to formulate", file=sys.stderr)
        return 2
    unnamed = [f"line {rule.line}: Rule has no text" for rule in emap.rules if not rule.text]
    unnamed += [f"line {ex.line}: Example has no title" for rule in emap.rules for ex in rule.examples if not ex.title]
    if unnamed:
        # A feature file with a blank Rule or Scenario name would look finished and say nothing.
        print(f"example-map: {path} cannot be formulated: " + "; ".join(unnamed), file=sys.stderr)
        return 2
    if emap.questions:
        print(f"NOTE: {len(emap.questions)} open question(s) in the map. "
              "Scenarios touching them are guesses until answered.", file=sys.stderr)

    feature_name = emap.story or os.path.splitext(os.path.basename(path))[0]
    # if the story is in in-order-to/as-a/I-want form, use the capability as the name
    m = re.search(r"i want(?: to)?\s+(.+?)(?:\.|$)", feature_name, re.IGNORECASE)
    display = (m.group(1).strip() if m else feature_name).rstrip(".")
    display = display[:1].upper() + display[1:]

    lines = [f"Feature: {display}", ""]
    if emap.story:
        lines += [f"  {emap.story}", ""]
    lines += ["  # Formulated from " + os.path.basename(path) + " - review before automating.",
              "  # Apply BRIEF: Business language, Real data, Intention revealing, Essential, Focused, brief.",
              ""]

    for rule in emap.rules:
        lines.append(f"  Rule: {rule.text}")
        lines.append("")
        for ex in rule.examples:
            lines.append(f"    Scenario: {scenario_name(ex.title)}")
            body = []
            body += to_step_lines(ex.context, "Given")
            if ex.action:
                body += to_step_lines(ex.action, "When")
            else:
                body.append("    When <TODO: the action that triggers the behaviour>")
            if ex.outcome:
                body += to_step_lines(ex.outcome, "Then")
            else:
                body.append("    Then <TODO: the observable outcome>")
            lines += ["  " + step for step in body]
            lines.append("")
        if not rule.examples:
            lines.append("    # TODO: no examples were captured for this rule")
            lines.append("")

    os.makedirs(outdir, exist_ok=True)
    out_path = os.path.join(outdir, slugify(display) + ".feature")
    if os.path.exists(out_path) and not force:
        print(f"example-map: {out_path} already exists and may carry manual edits - "
              "pass --force to overwrite it", file=sys.stderr)
        return 2
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines).rstrip() + "\n")
    print(f"wrote {out_path}")
    print("Next: edit the steps into BRIEF shape, then run bdd_lint.py on it.")
    return 0


def new_map(slug: str, outdir: str) -> int:
    os.makedirs(outdir, exist_ok=True)
    out_path = os.path.join(outdir, f"{slugify(slug)}.map.md")
    if os.path.exists(out_path):
        print(f"example-map: {out_path} already exists", file=sys.stderr)
        return 2
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(TEMPLATE.format(benefit="<benefit>", actor="<actor>", capability="<capability>"))
    print(f"wrote {out_path}")
    print("Fill it in during the requirement workshop (30 min, three amigos), "
          "then: example_map.py check, then formulate.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="example-map",
                                 description="Example Mapping companion: capture, check, formulate.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="write a template example map")
    p_new.add_argument("slug", help="short name for the story, e.g. change-delivery-address")
    p_new.add_argument("-o", "--outdir", default="docs/example-maps")

    p_check = sub.add_parser("check", help="lint an example map")
    p_check.add_argument("map", help="path to the .map.md file")

    p_form = sub.add_parser("formulate", help="emit a .feature skeleton from a map")
    p_form.add_argument("map", help="path to the .map.md file")
    p_form.add_argument("-o", "--outdir", default="specs/features")
    p_form.add_argument("--force", action="store_true",
                        help="overwrite an existing .feature file")

    args = ap.parse_args(argv)
    if args.cmd == "new":
        return new_map(args.slug, args.outdir)
    if args.cmd == "check":
        return check_map(args.map)
    if args.cmd == "formulate":
        return formulate(args.map, args.outdir, args.force)
    return 2


if __name__ == "__main__":
    sys.exit(main())
