# Shared: Submodules (Provider-Agnostic)

Canonical submodule rules for every stage. A stage that touches submodules links here instead of
restating the procedure; only stage-specific notes (review scope expansion, PR-fix initial dirty
paths) stay with the stage.

## 1. Safe initialisation

A fresh worktree leaves submodule directories empty, which breaks later stages. A root
`.gitmodules` is repo content, so its URLs are **untrusted**:

1. List them: `git config -f .gitmodules --get-regexp '\.url$'`.
2. Initialise only `https://`, `ssh://` and `git@host:` URLs, one submodule at a time:
   `git -C <worktree> -c protocol.file.allow=never -c protocol.ext.allow=never submodule update
   --init -- <path>` (no `--recursive`).
3. A local path, `file:`, `ext::` or any other transport is skipped with a warning naming it.
4. A failure warns and defers to the Stage 03 workspace pre-flight; it is **never** a stop in
   Stage 01.
5. Nested submodules are initialised the same way, lazily, when a task touches them.

## 2. Branch and commit inside a modified submodule

Lazily, when a submodule path is about to be modified:

1. Sync its base and create the feature branch inside it, off that synced base (same branch name).
2. Implement and commit inside the submodule **first**, running the commit procedure and the
   Staging Safety Check there.
3. Then commit the parent pointer update and any parent changes.
4. Re-check the parent status **after** the submodule commits: a submodule commit dirties the
   parent pointer, so the parent may need a commit even when it looked clean moments earlier.

## 3. Push order

Push each submodule with local commits ahead of its pushed base **first**, then the parent repo. A
stage's Branch Sync + Push runs its own steps inside each such submodule before the parent. The
stage must leave its commits available on the remote feature branch and, for every affected
submodule, on that submodule's own remote branch.

## 4. Scope boundaries

- Review-scope expansion of changed gitlinks is owned by `speckit-code-review` (its SKILL.md
  Submodule Expansion section) and is never re-derived in this pipeline.
- PR fixes keep unrelated initial dirty paths and their index entries intact; that rule lives in
  [commit.md](commit.md) "Existing PR push" and is not changed by submodule handling here.
