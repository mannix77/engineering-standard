#!/usr/bin/env python3
"""check_specs.py - BDD/TDD spec ratchet for this repository.

Runs the vendored linters (tools/bdd/bdd_lint.py on feature files,
tools/bdd/tdd_lint.py on tests) and compares finding counts against
tools/bdd/baseline.json. The build fails only if a count RISES above the
baseline - existing debt is tolerated, new debt is not.

Usage:
    python3 tools/bdd/check_specs.py               # gate (CI / pre-commit)
    python3 tools/bdd/check_specs.py --update-baseline   # ratchet down after cleanup

The baseline should only ever go DOWN. When you clean up findings, run
--update-baseline and commit the smaller numbers.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BASELINE_PATH = os.path.join(HERE, "baseline.json")

SEVERITIES = ("error", "warn", "info")
# info findings are advisory; the ratchet gates errors and warnings
GATED = ("error", "warn")


def run_linter(script: str, paths: list, ignore: list, extra_args: list) -> dict:
    cmd = [sys.executable, os.path.join(HERE, script), *paths, "--format", "json", *extra_args]
    if ignore:
        cmd += ["--ignore", ",".join(ignore)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if proc.stderr.strip():
        # a file the linter could not read is a hole in the gate, not a detail
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode == 2:
        sys.exit(2)
    if proc.stderr.strip():
        sys.exit(2)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        print(f"{script}: could not parse output:\n{proc.stdout[:500]}", file=sys.stderr)
        sys.exit(2)
    counts = {s: 0 for s in SEVERITIES}
    for f in data.get("findings", []):
        counts[f["severity"]] += 1
    return {"counts": counts, "findings": data.get("findings", [])}


def main() -> int:
    update = "--update-baseline" in sys.argv

    with open(BASELINE_PATH) as fh:
        baseline = json.load(fh)

    results = {}
    for name, spec in baseline["targets"].items():
        script = spec["linter"]
        paths = [p for p in spec["paths"] if os.path.exists(os.path.join(ROOT, p))]
        if not paths:
            print(f"{name}: no paths exist yet, skipping")
            continue
        results[name] = run_linter(script, paths, spec.get("ignore", []), spec.get("extra_args", []))

    failed = False
    for name, res in results.items():
        base = baseline["targets"][name].get("allowed", {})
        cur = res["counts"]
        row = "  ".join(f"{s}={cur[s]}/{base.get(s, 0)}" for s in SEVERITIES)
        print(f"{name}: {row}  (current/baseline)")
        for sev in GATED:
            if cur[sev] > base.get(sev, 0):
                failed = True
                print(f"  FAIL: {sev} findings rose {base.get(sev, 0)} -> {cur[sev]}. "
                      f"New specs/tests must lint clean; run the linter locally to see them:")
                worst = [f for f in res["findings"] if f["severity"] == sev][:10]
                for f in worst:
                    print(f"    {f['file']}:{f['line']}  {f['rule']}  {f['message'][:90]}")

    if update:
        # the baseline may only go DOWN - a rise means new findings to fix,
        # never a number to bump (see CLAUDE.md)
        if failed:
            print("refusing to update: counts rose above the baseline. "
                  "Fix the new findings instead.", file=sys.stderr)
            return 1
        for name, res in results.items():
            allowed = baseline["targets"][name].get("allowed", {})
            baseline["targets"][name]["allowed"] = {
                s: min(res["counts"][s], allowed.get(s, res["counts"][s]))
                for s in SEVERITIES
            }
        with open(BASELINE_PATH, "w") as fh:
            json.dump(baseline, fh, indent=2)
            fh.write("\n")
        print(f"baseline updated: {BASELINE_PATH}")
        return 0

    if failed:
        print("\nspec ratchet FAILED - fix the new findings (or, if a rule is genuinely "
              "wrong for this repo, discuss adding it to the ignore list in baseline.json).")
        return 1

    # invite tightening when debt was paid down
    for name, res in results.items():
        base = baseline["targets"][name].get("allowed", {})
        if any(res["counts"][s] < base.get(s, 0) for s in GATED):
            print(f"{name}: counts dropped below baseline - run with --update-baseline "
                  "and commit to lock in the improvement.")
    print("spec ratchet OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
