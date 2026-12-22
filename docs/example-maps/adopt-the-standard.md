# Story: In order to start every code project from the same engineering practices, as the owner of several repositories, I want one command that installs the standard into a repository and keeps it current

## Rule: Adopting puts the standard's tooling to use
- Example: The one where a new repository adopts the standard
  - Context: a git repository with no standard files
  - Action:  the owner adopts the standard
  - Outcome: the hooks, attribution scripts, spec linters, workflows and policy documents are present, and git uses the standard's hooks

## Rule: Adopting never discards what the project already wrote
- Example: The one where the repository already has agent instructions
  - Context: a repository whose CLAUDE.md describes the project
  - Action:  the owner adopts the standard
  - Outcome: the project's description is still there and the standard's section follows it
- Example: The one where the repository already has Claude settings
  - Context: a repository whose Claude settings grant a permission
  - Action:  the owner adopts the standard
  - Outcome: the permission is kept and the attribution hooks are registered

## Rule: Adopting again updates the standard without duplicating it
- Example: The one where the standard is adopted twice
  - Context: a repository that has adopted the standard
  - Action:  the owner adopts the standard again
  - Outcome: CLAUDE.md holds one standard section and each hook is registered once
- Example: The one where the project has paid down lint debt
  - Context: an adopted repository whose spec baseline the project has lowered
  - Action:  the owner adopts the standard again
  - Outcome: the project's baseline is unchanged

## Rule: Existing test debt is recorded, not hidden and not blocking
- Example: The one where the repository has tests that break the lint rules
  - Context: a repository with a test that asserts nothing
  - Action:  the owner adopts the standard
  - Outcome: the spec ratchet passes and the baseline records that finding

## Rule: A repository can tell whether its copy of the standard has drifted
- Example: The one where a managed file was edited locally
  - Context: an adopted repository where a managed script has been changed
  - Action:  the owner checks the repository against the standard
  - Outcome: the check fails and names the changed file
- Example: The one where nothing was edited
  - Context: an adopted repository
  - Action:  the owner checks the repository against the standard
  - Outcome: the check passes

## Rule: Every commit in an adopted repository declares its AI provenance
- Example: The one where a person commits by hand
  - Context: an adopted repository and no AI session
  - Action:  a change is committed
  - Outcome: the commit declares that no AI assisted

## Questions
- Should a project's copy update itself from the standard in CI? (owner: repository owner) — not in the first version; `adopt --check` reports drift and a person re-adopts.
