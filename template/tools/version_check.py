#!/usr/bin/env python3
"""version_check.py - every repository and component has a version (docs/ENGINEERING_STANDARD.md, section 9).

    VERSION              the repository's version: one line, MAJOR.MINOR.PATCH
    COMPONENTS           optional; one directory per line for each separately released component
    <component>/VERSION  that component's version, in the same form

The check fails when a version is missing or malformed, when COMPONENTS names something that is
not a directory inside the repository or names it twice and, with --base, when a version is lower
than it is on that commit. Blank lines and lines starting with # in COMPONENTS are ignored.
No third-party dependencies.

Usage:
    python3 tools/version_check.py                 check the files in the current directory
    python3 tools/version_check.py --staged        check what is staged for commit instead
    python3 tools/version_check.py --base REF      also refuse a version lower than on REF
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

VERSION = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def parse(text: str):
    """The (major, minor, patch) a version file holds, or None if it is not one."""
    match = VERSION.fullmatch(text.strip())
    return tuple(int(part) for part in match.groups()) if match else None


def git_show(root: Path, spec: str):
    """The text of `spec` (REF:path, or :path for the index), or None if there is no such file."""
    shown = subprocess.run(["git", "show", spec], cwd=root, capture_output=True, text=True, timeout=30)
    return shown.stdout if shown.returncode == 0 else None


def reader(root: Path, staged: bool):
    """A function giving the text of a file by name, or None if it does not exist."""
    if staged:
        return lambda name: git_show(root, f":{name}")
    return lambda name: (root / name).read_text() if (root / name).is_file() else None


def components(listing: str | None) -> tuple:
    """(component directories, problems) from the text of COMPONENTS."""
    names, problems = [], []
    for number, line in enumerate((listing or "").splitlines(), 1):
        name = line.strip().rstrip("/")
        if not name or name.startswith("#"):
            continue
        parts = name.split("/")
        if name.startswith("/") or any(part in ("", ".", "..") for part in parts):
            problems.append(f"COMPONENTS:{number}: {name!r} is not a directory inside the repository")
        elif name in names:
            problems.append(f"COMPONENTS:{number}: {name!r} is listed twice")
        else:
            names.append(name)
    return names, problems


def check(root: Path, base: str | None, staged: bool = False) -> tuple:
    """(problems, report lines) for the repository at `root`."""
    read = reader(root, staged)
    names, problems = components(read("COMPONENTS"))
    report = []
    for label, name, owner in [("repository", "VERSION", "the repository")] + [
            (c, f"{c}/VERSION", f"the component '{c}'") for c in names]:
        text = read(name)
        if text is None and staged and (root / name).is_file():
            problems.append(f"{name}: not staged; run: git add {name}")
            continue
        if text is None:
            problems.append(f"{name}: missing; {owner} has no version")
            continue
        text = text.strip()
        version = parse(text)
        if version is None:
            problems.append(f"{name}: {text!r} is not MAJOR.MINOR.PATCH")
            continue
        before = parse(git_show(root, f"{base}:{name}") or "") if base else None
        if before is not None and version < before:
            problems.append(f"{name}: {text} is lower than {'.'.join(map(str, before))} on {base}")
            continue
        report.append(f"{label} {text}")
    return problems, report


def main(argv: list) -> int:
    args = list(argv)
    staged = "--staged" in args
    if staged:
        args.remove("--staged")
    base = None
    if args[:1] == ["--base"] and len(args) == 2:
        base = args[1]
    elif args:
        print(__doc__)
        return 2
    root = Path.cwd()
    if base and subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"], cwd=root,
                               capture_output=True, timeout=30).returncode != 0:
        print(f"version_check: {base} is not a commit in this repository")
        return 2
    problems, report = check(root, base, staged)
    print("\n".join(problems or report))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
