Feature: Adopting the engineering standard
  One command installs the standard into a repository and keeps it current,
  without discarding anything the project wrote itself.

  Rule: Adopting puts the standard's tooling to use

    Scenario: A new repository adopts the standard
      Given a repository with no standard files
      When the owner adopts the standard
      Then the standard's tooling is in use

  Rule: Adopting never discards what the project already wrote

    Scenario: Existing agent instructions are kept
      Given a repository whose agent instructions describe the project
      When the owner adopts the standard
      Then the project's description is followed by the standard's section

    Scenario: Existing Claude settings are kept
      Given a repository whose Claude settings grant a permission
      When the owner adopts the standard
      Then the permission is kept alongside the attribution hooks

  Rule: Adopting again updates the standard without duplicating it

    Scenario: The standard is adopted twice
      Given a repository that has adopted the standard
      When the owner adopts the standard
      Then the standard appears exactly once

    Scenario: A lowered baseline survives adopting again
      Given an adopted repository whose spec baseline the project has lowered
      When the owner adopts the standard
      Then the project's baseline is unchanged

  Rule: Existing test debt is recorded, not hidden and not blocking

    Scenario: A repository with a test that asserts nothing
      Given a repository with a test that asserts nothing
      When the owner adopts the standard
      Then the spec ratchet passes with that finding recorded

  Rule: A repository can tell whether its copy of the standard has drifted

    Scenario: A managed file was edited locally
      Given an adopted repository where a managed script has been changed
      When the owner checks the repository against the standard
      Then the check fails naming the changed script

    Scenario: Nothing was edited
      Given a repository that has adopted the standard
      When the owner checks the repository against the standard
      Then the check passes

  Rule: Every commit in an adopted repository declares its AI provenance

    Scenario: A person commits by hand
      Given a repository that has adopted the standard
      When a change is committed outside an AI session
      Then the commit declares that no AI assisted
