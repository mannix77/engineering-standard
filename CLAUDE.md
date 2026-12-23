# engineering-standard

<!-- engineering-standard:begin v1.1.1 -->
## Engineering standard (required)

This repository follows the engineering standard in
[`docs/ENGINEERING_STANDARD.md`](docs/ENGINEERING_STANDARD.md). Read it before changing anything.
In short:

- **Specification first**: example map (`docs/example-maps/`), feature file (`tests/features/`),
  a test seen failing, then the code.
- **One small change per branch and pull request.** Nothing is committed directly to `main`.
- **Check every new test against section 2** ("Tests that cannot pass for the wrong reason").
- **Review the diff ourselves before pushing**: by hand, with `/code-review`, and with a
  fresh-context reviewer.
- **Never raise a lint baseline** to make a failure go away.
- **Raise the version with the behaviour** (section 9): `VERSION` at the root, and a `VERSION` in
  each component directory listed in `COMPONENTS`. Major breaks users, minor adds, patch fixes.

Gates, run by the pre-commit hook and in CI:

```bash
python3 tools/bdd/check_specs.py        # spec ratchet (counts may only go down)
python3 tools/test_rules.py tests       # no wall clock, sleeping, network, inherited test classes
python3 tools/version_check.py          # the repository and every component has a version
```

### AI attribution

Commit trailers are added automatically by `.githooks/prepare-commit-msg` (run
`bash scripts/ai-attribution/setup.sh` once per clone). If a commit is refused with "no model id
recorded", run `setup.sh --global-hooks` or `git config ai.model <model-id>`. When opening a pull
request, fill the **AI Attribution** block with real values (`AI-Model`, `AI-Session`,
`AI-Transcript`), or `AI-Assisted: none`. Full policy: [`docs/AI_ATTRIBUTION.md`](docs/AI_ATTRIBUTION.md).

Rules this repository departs from, and why, are listed outside this block (standard, section 8).
This block is managed by `engineering-standard`; edit the standard, not the block.
<!-- engineering-standard:end -->
