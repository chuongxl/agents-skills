# PR fix: Stage 03 implementation and review

Emit the normal stage start. Implement the requested fix and regression tests in the validated
worktree, using the selected provider where applicable and without requiring a new spec or tasks
file. Use the fetched PR base SHA to find the merge base and review the **full** PR change set
plus this run's staged and unstaged changes; exclude and preserve unrelated initial dirty changes.

When no matching spec or tasks exist, give the implementer the PR/request basis, intended changes
and relevant project context instead of a nonexistent plan path. Identify touched workspaces from
the requested fix and changed paths rather than a tasks artifact, and apply the shared workspace
pre-flight plus the submodule rules in [../shared/submodules.md](../shared/submodules.md) to those
workspaces. Pass `coding_rules` to the implementer
and to `speckit-code-review` when Stage 01 set it, along with the Project Context
`project_context` when this run loaded one. Always pass `caller_gates: ["git-hooks"]` to
`speckit-code-review`, since R2c runs the hooks; a PR fix adds no dependency the PR or request does not
call for.

When Stage 02 identified a relevant spec, invoke `speckit-code-review` inline in **spec-aware mode**
with that spec and the merge-base `base_ref`, passing the initial dirty paths as
`exclude_worktree_paths`. When there are initial dirty paths, confirm support with a targeted search
of the installed `speckit-code-review/SKILL.md` that will actually run — it must define
`exclude_worktree_paths` under Inputs (added in v0.0.5). Search only that section, never loading the
file into context: `awk '/^## /{s=$0} index($0,"exclude_worktree_paths") && s=="## Inputs"{print NR; exit}' <file>`
must print a line number; do not substitute the repo copy or infer support from `speckit-auto`'s
version. If absent, stop with the diagnostic "update `speckit-code-review` to v0.0.5 or later to
review a dirty PR-fix worktree", rather than treating an unscoped review as passing. Also check that
the fix request is addressed.

With no matching spec, invoke `speckit-code-review` inline in **lightweight mode** (no spec in
scope). Pass the merge-base `base_ref` and, when present, `exclude_worktree_paths` (same support
check as above). The lightweight review covers correctness, security, logic errors, missing
regression tests for the changed behavior, and risky regressions against the PR description/request
and existing behavior. Record the review's JSON result (`review_mode: "lightweight"`,
`spec_in_scope: false`) and its actual findings; never claim `Business cover` or a spec pass. Fix
blocking findings and repeat the same review and checks until clear or the existing circuit breaker
fires. Do not treat an unchanged fix as successful without evidence that the requested behavior
already works.

Run the existing R2c project checks and changed-file formatting checks for the fix. A full
repository check failure is `pre-existing` only when the same command reproduces the same
unrelated failure against the baseline in an isolated checkout; record the evidence. A failure
introduced by this run remains blocking. Preserve and report unavailable checks honestly.
Emit the normal stage finish only after the applicable review and checks pass, and enter Stage 04.
