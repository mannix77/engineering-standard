# Engineering standard

How code is written, tested, reviewed and attributed in every repository that adopts this
standard. Section numbers are stable; tools and reviews cite them (for example "rule 2.10").

A repository adopts the standard with `bin/adopt` from the `engineering-standard` repository. The
adopted copy of this file is `docs/ENGINEERING_STANDARD.md`. A project may depart from a rule only
by recording the departure and its reason in its own `CLAUDE.md` (section 8).

These rules apply to every change, whether a person or an AI agent makes it.

## 1. How a change is made

1. **Specification first.** New behaviour starts as an example map in `docs/example-maps/`
   (`python3 tools/bdd/example_map.py new <story>`). Answer its questions, then formulate it into
   a feature file in `tests/features/`, organised by capability, not by story or ticket.
2. **Then a failing test.** Write the test, run it, and watch it fail for the right reason before
   writing the code. A test that was never seen failing has not been shown to test anything.
3. **Then the smallest change that passes**, then refactor with the tests green.
4. **One small change per branch and pull request**, branched from the latest `main`. Nothing is
   committed directly to `main`. A pull request that grows past one coherent change is split.
5. **Run the whole test suite before every push.** Continuous integration runs it again; a pull
   request merges only when it is green.
6. **Do not add a dependency, a service or a build step without saying why** in the pull request.

## 2. Tests that cannot pass for the wrong reason

Check every new test against this list before pushing. Rules 10, 12 and 13 are also checked by
`tools/test_rules.py`; the rest need a reader.

1. **Assert the outcome, not that something ran.** Check the returned value, the request that was
   sent, the saved record; not just that a handler was called.
2. **Pair "X did not happen" with "Y did".** An absence check alone also passes when nothing
   happens at all.
3. **Assert the precondition the test depends on.** If the point is "the data survives a bad
   answer", also assert the good data was there first.
4. **Assert every output.** If a function returns several values, compare all of them.
5. **Take expected values from the source of truth**: a published specification, a literal, a
   file on disk. Never rebuild the expectation with the code's own rule.
6. **Cover the whole set, not the one instance a review named.** If one field or one request is
   flagged, find the others in the same change.
7. **A parity or differential test also asserts the expected result.** "Both agree" passes when
   both are wrong the same way.
8. **Cure a tautological test with an independent expected value**, never with a weaker assertion.
9. **Pin both sides of every threshold** (accepted just inside, refused just outside), and test
   isolation in both directions.
10. **Do not depend on the wall clock or the machine's time zone.** Pass `now` and the time zone
    in. A fixed date that happens to be in the future can pass against the bug.
11. **Guarantees about what is stored or sent** are asserted on what the real entry point writes
    or sends, not on a helper's return value.
12. **No test touches the network, and nothing waits without a timeout.** Requests go through a
    scripted transport or a fake.
13. **Share fixtures through helpers, never by inheriting a concrete test class** (that runs its
    tests twice). After adding tests, check the count of tests run rose by exactly the number added.

Test names say what should happen (`test_should_refuse_an_expired_key`). One behaviour per test,
no branching in a test. `tools/bdd/tdd_lint.py` checks the shape.

## 3. Mutation checks

When a test is meant to guard a line, break that line in a scratch copy and run the suite: the
test must fail. Confirm the edit applied and the code still builds before counting failures; a
mutation that did not apply proves nothing.

## 4. Before you push

1. **Review the diff ourselves first**, in three passes, before any paid or external review:
   by hand against section 2; with the `/code-review` skill; and with a fresh reviewer that has
   none of the session's context and is given the files and this standard, never our conclusions.
2. **Run it, do not guess it.** An expected value comes from running the code and judging the
   result, or from a published fact; never from memory. Copy identifiers from tool output.
3. **Open the pull request as a draft**, mark it ready once our own review is clean, and push
   fixes for a review in one batch.
4. **Read the pull request and its linked issues before changing it.** A decision recorded there
   outranks a tool's finding; if a change would reverse one, stop and ask.

## 5. AI attribution

Every commit and pull request declares its AI provenance: `AI-Model`, `AI-Session` and
`AI-Transcript`, or `AI-Assisted: none`. The commit hook adds the trailers; continuous integration
rejects blanks and placeholders. The person who commits stays accountable. Full policy:
`docs/AI_ATTRIBUTION.md`.

Transcripts can hold credentials, internal details or protected health information. Archive them
only to a private, access-controlled place the project's owner has approved for that project's
data. The default keeps them on the developer's machine.

## 6. Secrets and sensitive data

1. No key, token, password or connection string is written to any file in the repository, to a
   commit message, or to infrastructure state. They live in a secrets manager.
2. Protected health information and personal data never appear in tests, fixtures, logs or
   telemetry. Rules that protect them have no override.
3. Untrusted input is skipped and counted, never fatal; an answer that is mostly junk is refused
   and the last good state is kept.

## 7. Reporting

Say what was run and what was not. Name what was simulated. A check that was skipped is reported
as skipped, and a failing test is reported with its output.

## 8. Departing from a rule

A project records any rule it does not intend to satisfy in its `CLAUDE.md`, with the reason, so
nobody spends a day "fixing" it and the lint baseline is not mistaken for debt. Lint baselines may
only go down; a baseline is never raised to make a failure go away.

## 9. Versions

`tools/version_check.py` checks, in the pre-commit hook and in continuous integration, that each
version exists, is well formed and has not gone down. Everything else here needs a reader.

1. **Every repository has a version.** It is the one line in `VERSION` at the root of the
   repository, written `MAJOR.MINOR.PATCH`. Adopting the standard starts a repository at `0.1.0`;
   a project that already has a version puts that in `VERSION` instead.
2. **Every component that is built, deployed or released on its own has its own version.** A
   repository with more than one lists each component's directory in `COMPONENTS` at the root,
   one per line, and each of those directories holds its own `VERSION`. The root `VERSION` is then
   the version of the repository as a whole and rises whenever any component's does.
3. **The version rises in the pull request that changes what the thing does**: the major number
   for a change that breaks its users, the minor for new behaviour, the patch for a fix. A change
   to documentation or tests alone needs no new version.
4. **A version never goes down and is never used twice.** The check refuses a commit whose
   version is lower than it was where the branch left the main branch, and a pull request whose
   version is lower than the target branch's.
5. **`VERSION` is the source of truth.** A package manifest, image tag or build setting that also
   carries the version reads it from `VERSION` or is kept equal to it.
6. **A release is tagged with its version**: `v1.4.0` for the repository, and the component's
   directory then the version, `api-v1.4.0`, for a component.
