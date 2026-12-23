Feature: Versioning every repository and component
  Every repository carries a version number, and so does each separately
  released component inside it, so anyone can say exactly which build is running.

  Rule: Every repository has a version

    Scenario: A repository that never had a version adopts the standard
      Given a repository with no version
      When the owner adopts the standard
      Then the repository is at version 0.1.0

    Scenario: The owner is told the starting version is an assumption
      Given a repository with no version
      When the owner adopts the standard
      Then the owner is told to replace 0.1.0 with the project's real version

    Scenario: A repository that already has a version adopts the standard
      Given a repository at version 2.3.4
      When the owner adopts the standard
      Then the repository is at version 2.3.4

    Scenario: The repository's version was removed
      Given an adopted repository whose version has been removed
      When the versions are checked
      Then the check fails saying the repository has no version

    Scenario: A repository whose version is not a version number adopts the standard
      Given a repository at version 2.0
      When the owner adopts the standard
      Then the owner is told that version 2.0 needs fixing

  Rule: A version is three numbers, major.minor.patch

    Scenario: The repository's version is not a version number
      Given an adopted repository whose version reads "latest"
      When the versions are checked
      Then the check fails naming the repository's version

    Scenario: The repository's version is well formed
      Given an adopted repository at version 2.3.4
      When the versions are checked
      Then the check passes reporting the repository at 2.3.4

  Rule: Each separately released component has its own version

    Scenario: Two components are versioned
      Given an adopted repository with a billing service at 1.4.0 beside a worker at 0.2.1
      When the versions are checked
      Then the check passes reporting each component's version

    Scenario: A component's version is not a version number
      Given an adopted repository whose worker's version reads "v2"
      When the versions are checked
      Then the check fails naming the worker's version

    Scenario: A declared component has no version
      Given an adopted repository that declares a worker with no version
      When the versions are checked
      Then the check fails saying the worker has no version

  Rule: A version never goes down

    Scenario: A change lowers a component's version
      Given an adopted repository whose billing service went from 1.4.0 to 1.3.9
      When the versions are checked against the earlier commit
      Then the check fails naming the billing service's version

    Scenario: A change raises a component's version
      Given an adopted repository whose billing service went from 1.4.0 to 1.10.0
      When the versions are checked against the earlier commit
      Then the check passes reporting the billing service at 1.10.0

    Scenario: A commit lowers the repository's version
      Given an adopted repository committed at 0.1.0 with 0.0.9 staged
      When the staged change is committed
      Then the commit is refused naming the repository's version

    Scenario: The staged version is lower than the working copy shows
      Given an adopted repository committed at 0.1.0 with 0.0.9 staged under a working copy at 0.2.0
      When the staged change is committed
      Then the commit is refused naming the repository's version

    Scenario: The adopted version was never staged
      Given an adopted repository whose version is not staged
      When the staged change is committed
      Then the commit is refused saying the version is not staged

    Scenario: A mistaken version on a branch is corrected
      Given a branch that raised 0.1.0 to 2.0.0 by mistake with 0.2.0 staged
      When the staged change is committed
      Then the branch is at version 0.2.0
