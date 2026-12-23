#!/usr/bin/env python3
"""version_check.py - every repository and component has a version (docs/ENGINEERING_STANDARD.md, section 9).

    VERSION              the repository's version: one line, MAJOR.MINOR.PATCH
    COMPONENTS           optional; one directory per line for each separately released component
    <component>/VERSION  that component's version, in the same form

The check fails when a version is missing or malformed, when COMPONENTS names something that is
not a directory inside the repository or names it twice and, with --base, when a version is lower
than it was where the current work left that commit (their merge base, so a branch that is merely
behind is not refused). A component that is a submodule is read from its own checkout. Blank lines and lines starting with # in COMPONENTS are ignored.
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


def on_disk(root: Path, name: str):
    return (root / name).read_text() if (root / name).is_file() else None


def is_submodule(root: Path, directory: str) -> bool:
    """Whether the index holds `directory` as another repository, whose files it therefore does not list."""
    entry = subprocess.run(["git", "ls-files", "-s", "--", directory], cwd=root, capture_output=True, text=True,
                           timeout=30)
    return entry.stdout.startswith("160000 ")


def reader(root: Path, staged: bool):
    """A function giving the text of a file by name, or None if it does not exist."""
    if not staged:
        return lambda name: on_disk(root, name)

    def read_staged(name: str):
        parent = name.rpartition("/")[0]
        if parent and is_submodule(root, parent):
            return on_disk(root, name)
        return git_show(root, f":{name}")
    return read_staged


def fork_point(root: Path, base: str) -> str:
    """The commit where the current work left `base`; `base` itself if they share no history."""
    merged = subprocess.run(["git", "merge-base", "HEAD", base], cwd=root, capture_output=True, text=True, timeout=30)
    return merged.stdout.strip() if merged.returncode == 0 and merged.stdout.strip() else base


def inside(root: Path, name: str) -> bool:
    """Whether `name`, with any links followed, is still inside the repository."""
    home = root.resolve()
    return home in (root / name).resolve().parents


def components(root: Path, listing: str | None) -> tuple:
    """(component directories, problems) from the text of COMPONENTS."""
    names, problems = [], []
    for number, line in enumerate((listing or "").splitlines(), 1):
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        name = entry.rstrip("/") or entry
        parts = name.split("/")
        if name.startswith("/") or any(part in ("", ".", "..") for part in parts) or not inside(root, name):
            problems.append(f"COMPONENTS:{number}: {name!r} is not a directory inside the repository")
        elif name in names:
            problems.append(f"COMPONENTS:{number}: {name!r} is listed twice")
        else:
            names.append(name)
    return names, problems


def check(root: Path, base: str | None, staged: bool = False) -> tuple:
    """(problems, report lines) for the repository at `root`."""
    read = reader(root, staged)
    start = fork_point(root, base) if base else None
    listing = read("COMPONENTS")
    names, problems = components(root, listing)
    if listing is None and staged and (root / "COMPONENTS").is_file():
        problems.append("COMPONENTS: not staged; run: git add COMPONENTS")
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
        before = parse(git_show(root, f"{start}:{name}") or "") if start else None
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
