# Gitflow for CIX Operations

Use Gitflow in the public [CIX Operations repository](https://github.com/cix-project/cix-operations).
`develop` integrates work for the next release. `main` is the default branch
and carries released history. Verify the repository and current branch commits
before preparing work.

| Work | Start from | Pull request target |
| --- | --- | --- |
| Feature, routine fix or documentation | Current `develop`, using `feature/<topic>` | `develop` |
| Release | Current `develop`, using `release/<version>` | `main` |
| Urgent fix for a released version | Explicitly selected, certified released `main` commit, using `hotfix/<topic>` | `main` |

The current integration owner verifies the exact candidate and target base,
independent review, applicable required checks and live branch protections
before merging. Bind qualification to the reviewed source and refresh affected
checks and review when the candidate or relevant base changes. Verify the actual
merge commit and tree. Preserve `main` and `develop`, and use the normal
protected pull request path without a bypass or force push.

For an authorized release or hotfix, independently qualify the exact candidate
before promotion to `main`. The release owner verifies the merged commit and
creates the approved immutable version tag on that commit. Return the resulting
fixes from `main` to `develop` through a separately reviewed pull request.
Preserve `develop` history and verify each destination separately. An
unresolved merge or tag outcome requires readback under the original operation
before any retry.

This guide describes source delivery. Apply the current authorization and holds
in the [repository instructions](../AGENTS.md) before any release, publication
or service action. Confirm which checks are supported and authorized for the
selected change. Keep private inputs and evidence out of public branches and
pull requests.
