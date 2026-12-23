# Story: In order to say exactly which build of anything is running or was released, as the owner of several repositories, I want every repository and every separately released component in it to carry a version number

## Rule: Every repository has a version
- Example: The one where a repository that never had a version adopts the standard
  - Context: a repository with no version file
  - Action:  the owner adopts the standard
  - Outcome: the repository starts at version 0.1.0 and the owner is told to replace it with the project's real version if it has one
- Example: The one where the repository already has a version
  - Context: a repository at version 2.3.4
  - Action:  the owner adopts the standard
  - Outcome: the repository is still at version 2.3.4
- Example: The one where the version file was deleted
  - Context: an adopted repository whose version file has been removed
  - Action:  the versions are checked
  - Outcome: the check fails saying the repository has no version
- Example: The one where the existing version is not a version number
  - Context: a repository whose version reads "2.0"
  - Action:  the owner adopts the standard
  - Outcome: the version is left as "2.0" and the owner is told it needs fixing

## Rule: A version is three numbers, major.minor.patch
- Example: The one where the version is not a version number
  - Context: an adopted repository whose version reads "latest"
  - Action:  the versions are checked
  - Outcome: the check fails naming the version file
- Example: The one where the version is well formed
  - Context: an adopted repository
  - Action:  the versions are checked
  - Outcome: the check passes

## Rule: Each separately released component has its own version
- Example: The one where two components are versioned
  - Context: an adopted repository with a billing service component at 1.4.0 and a worker component at 0.2.1
  - Action:  the versions are checked
  - Outcome: the check passes and reports the repository, the billing service and the worker with their versions
- Example: The one where a component's version is malformed
  - Context: an adopted repository whose worker component's version reads "v2"
  - Action:  the versions are checked
  - Outcome: the check fails naming the worker's version file
- Example: The one where a declared component has no version
  - Context: an adopted repository that declares a worker component with no version file
  - Action:  the versions are checked
  - Outcome: the check fails saying the worker has no version

## Rule: A version never goes down
- Example: The one where a change lowers a component's version
  - Context: an adopted repository whose billing service component was committed at 1.4.0 and now reads 1.3.9
  - Action:  the versions are checked against the earlier commit
  - Outcome: the check fails naming the billing service's version file
- Example: The one where a change raises a version
  - Context: an adopted repository whose billing service component was committed at 1.4.0 and now reads 1.10.0
  - Action:  the versions are checked against the earlier commit
  - Outcome: the check passes
- Example: The one where a commit lowers the repository's version
  - Context: an adopted repository committed at 0.1.0 with 0.0.9 staged
  - Action:  the change is committed
  - Outcome: the commit is refused naming the repository's version file
- Example: The one where the version is staged lower than the working copy shows
  - Context: an adopted repository committed at 0.1.0 with 0.0.9 staged and 0.2.0 in the working copy
  - Action:  the change is committed
  - Outcome: the commit is refused, because the commit would hold 0.0.9
- Example: The one where the adopted version was never staged
  - Context: an adopted repository whose version file is on disk and not staged
  - Action:  another change is committed
  - Outcome: the commit is refused saying the version is not staged
- Example: The one where a mistaken version on a branch is corrected
  - Context: an adopted repository at 0.1.0 on main, with a branch whose last commit raised it to 2.0.0 by mistake and 0.2.0 now staged
  - Action:  the change is committed
  - Outcome: the commit is accepted, because 0.2.0 is not lower than main's 0.1.0

## Questions
- Should the check fail when a component's files change and its version does not? (owner: repository owner) — not in this version: a documentation or test-only change needs no bump, and a machine cannot tell which is which. The rule is in the standard and a reviewer applies it.
- Should merging to main create the release tag automatically? (owner: repository owner) — not in this version: it needs a workflow with write access to every repository. The standard names the tag format; tagging is by hand or by the project's own release workflow.
