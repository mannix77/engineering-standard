# engineering-standard

One standard for how code is written, tested, reviewed and attributed, and one command that
installs it into any repository.

- **[STANDARD.md](STANDARD.md)** is the standard: specification first, tests that cannot pass for
  the wrong reason, small pull requests, review before pushing, AI attribution, secrets, and a
  version number for every repository and component.
- **`bin/adopt`** installs it and keeps a repository current.

It combines the workflow of `stock-analyzer` (BDD/TDD ratchet, AI attribution) with the test
rules of `2026Ignite`.

## Adopt it in a repository

```bash
python3 bin/adopt ~/Projects/some-repo            # install, or update to this version
python3 bin/adopt ~/Projects/some-repo --check    # report drift; exit 1 if there is any
```

Then, in that repository: review the changes, commit them on a branch, and do the one-time steps
below.

### What adopting installs

| Installed | What it does | Owner |
| --- | --- | --- |
| `docs/ENGINEERING_STANDARD.md`, `docs/AI_ATTRIBUTION.md` | The rules | Standard (overwritten on update) |
| `.githooks/prepare-commit-msg` | Adds AI attribution trailers to every commit | Standard |
| `.githooks/pre-commit` | Runs the spec ratchet and the test rules when tests or features change | Standard |
| `tools/bdd/` | Example mapping, Gherkin and test-shape linters, the ratchet | Standard |
| `tools/test_rules.py` | Refuses tests that read the clock, sleep, reach the network or inherit test classes | Standard |
| `tools/version_check.py` | Refuses a missing, malformed or lowered version in the repository or any component | Standard |
| `scripts/ai-attribution/`, `.claude/hooks/` | Record the session's model, check trailers, archive transcripts | Standard |
| `.github/workflows/` | Attribution check and audit, spec ratchet, test rules and version check | Standard |
| `.github/PULL_REQUEST_TEMPLATE.md` | Summary and the AI Attribution block | Standard |
| `tools/bdd/baseline.json` | The repository's current lint findings, so old debt passes and new debt fails | Project (created once) |
| `VERSION` | The repository's version, started at `0.1.0` if it has none | Project (created once) |
| `COMPONENTS` | The directories of separately released components, each with its own `VERSION` | Project (written by hand, only if there are several) |
| `CLAUDE.md` | A marked block pointing agents at the standard; everything outside it is the project's | Shared |
| `.claude/settings.json` | The attribution hooks are added; other settings are kept | Shared |
| `.engineering-standard.json` | Which version was adopted, for `--check` | Standard |

### One-time steps adopting cannot do

1. **A tests workflow.** Running the project's own test suite in CI depends on its language, so
   adopting does not write it.
2. **GitHub settings.** A ruleset on `main` requiring the checks to pass, and squash merges that
   use the pull request title and description. See `docs/AI_ATTRIBUTION.md`.
3. **Where transcripts are archived.** The default keeps them on the developer's machine. Point a
   project at a shared archive only if that archive is approved for that project's data
   (standard, section 5).
4. **Components.** If the repository builds, deploys or releases more than one thing, list each
   component's directory in `COMPONENTS` and give each a `VERSION` (standard, section 9).
5. **Departures.** Record any rule the project does not intend to satisfy in its `CLAUDE.md`,
   with the reason (standard, section 8).

## Changing the standard

The standard follows itself: this repository has adopted its own template.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                    # the adopt scenarios and the linter's tests
python3 bin/adopt . && python3 bin/adopt . --check
```

A change starts in `docs/example-maps/` and `tests/features/`, like any other. Bump `VERSION`
when a managed file or `STANDARD.md` changes, then re-adopt in each repository.

## Limits

- `tools/test_rules.py` reads Python tests only. Other languages need their own check; `2026Ignite`
  has one for Swift.
- Nothing updates an adopted repository automatically. `--check` reports drift and a person
  re-adopts.
