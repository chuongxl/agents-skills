# Shared: Commit + Push Procedure (Provider-Agnostic)

Used by: the Stage 02 → Stage 03 spec/plan commit gate, the Stage 04 human-review commit (default
mode), the Stage 04 YOLO auto-commit, and Stage 06's final commit (verification artifacts plus spec
completion). The staging and commit procedure is identical; the message source and whether the call
site pushes differ:

| Call site | Message |
|-----------|---------|
| Stage 02 → 03 gate | auto: `docs(<artifact_id>): add spec, plan, and tasks` |
| Stage 04 default | asked from the user |
| Stage 04 YOLO | auto: `feat(<artifact_id>): <short summary from the spec or Jira summary>` |
| Stage 06 verification artifacts | auto: `chore(verify-<app>): update verification for <artifact_id>` |
| Stage 06 spec completion (same commit) | auto: `chore(spec): mark <artifact_id> completed` |

**Push policy — two pushes, never at Stage 04.** Stage 04 commits but never pushes: nothing is
published before Stage 06's `pr-publish` gate. The branch is pushed at the Stage 02 spec/plan
checkpoint and then once at Stage 06 after the final commit, so each round-trip carries all work
since the previous one. Once Stage 03 has started (`implementation_started: true` in run
state), every Stage 02 re-entry commits without pushing, because implementers commit as they go
and the branch may already carry implementation commits; so the implementation is never pushed
before Stage 06. A PR fix defers every push to its own Stage 06 procedure. When the Stage 06
commit contains both verification artifacts and the spec status change, use the spec-completion
message and list the verification-artifact files in the body.

`artifact_id` is always defined: the issue key (Jira key, or `gh-<n>`) in `--issue` runs, otherwise the artifact
folder's prefix-slug (e.g. `007-user-export`). Never emit a literal `<issue_id>` placeholder.
For a PR fix use the PR number as the message scope; no artifact folder is required.

## Existing PR push (`--pr-fix` only)

Apply staging and conditional-commit rules to this run's paths only. If initial changes cannot be
separated safely, stop with `policy_blocked`. Exclude unrelated paths recorded at intake from
the unaccounted-for-path check below, but retain the credential and scratch-path stop. Keep their
existing index entries intact: stage only this run's paths and commit with an explicit path list
(`git commit --only ... -- <paths>`), never a plain `git commit` that includes other staged work.
Do not include an initially dirty path in that list: `--only` commits its full worktree content,
not just selected hunks. Stop if the fix needs such a path and no safe separation is available.
If there are no run-owned paths to commit, skip the commit even when initial edits remain. Defer
all pushes at commit gates; Stage 06 uses
[../pr-fix/stage-06-finish.md](../pr-fix/stage-06-finish.md) after authorization instead of
Branch Sync + Push below. Never pull, rebase or force-push a PR head.

## Conditional Commit (Critical)

Implementers commit as they go, so the tree is often already clean by the time this runs; an
empty commit attempt exits non-zero and would produce a false failure. Every commit is therefore
conditional:

1. Check `git status --porcelain` in each repo before committing there.
2. **Empty output → skip that repo's commit** and log `already committed during Stage 03 (<n>
   commits on <branch>)`; verify the work with `git log <base-branch>..HEAD --oneline`. This is a
   success path, not a failure.
3. Non-empty → commit as below.

## Staging Safety Check (every call site, both modes)

Never `git add -A` or `git add .`: that publishes whatever happens to be untracked — a stray `.env`
copy, a key file, run evidence — and in `--yolo` nobody looks at the diff first. Before staging in a
repo:

1. List what would be committed: `git status --porcelain --untracked-files=all`.
2. **Stop with the paths quoted** (no commit, no push; `run_failed` `policy_blocked`) when any
   changed or untracked path matches `.env`, `.env.*` (except `.env.example`), `*.pem`, `*.key`,
   `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `*credentials*`, `*.kdbx`, or sits under `.speckit/`,
   `.superpowers/`, `.worktrees/` or a Stage 05 evidence folder. Do not "fix" it by deleting or
   ignoring the file yourself; say what it is and let the human decide.
3. Stage **by explicit path** (`git add -- <path> ...`) taken from the listing: the artifact folder
   plus the files the plan and tasks name. For a PR fix, use the PR request and identified fix
   scope when there is no spec or plan. A changed path not accounted for is surfaced, not staged
   (default mode: ask; `--yolo`: stop with the paths quoted). Exception: `.agents/skills/verify-<app>/`
   files that a Stage 05 pass of this run wrote are accounted for — at any commit before Stage 06
   (a Stage 04 re-entry after Investigate further or a YOLO mismatch) leave them unstaged and do
   not surface them; Stage 06's final commit stages them. When they are the only changes, there
   is nothing to commit: skip the commit as the conditional-commit success path.
4. When `gitleaks` is installed, run `gitleaks protect --staged --redact --no-banner`; a finding
   stops the commit with the file and line only, never the value. A missing `gitleaks` never
   blocks: `--yolo` notes "secret scan: skipped" in the report and PR body.

## With Submodules

If modified submodules exist, follow [submodules.md](submodules.md) §2: run the Staging Safety Check
and the commit inside each dirty submodule first (`git add -- <paths>` → `git commit -m
"<message>"`), then commit the parent pointer update and any parent changes. Re-check the parent
status afterwards, because a submodule commit dirties the parent pointer.

## Without Submodules

Staging Safety Check → `git add -- <paths>` → `git commit -m "<message>"`. A commit rejected by a
hook (pre-commit, commit-msg) runs the Hook Failure Loop in [git-hooks.md](git-hooks.md) instead of
failing; the same applies to every submodule and PR-fix commit.

## Branch Sync + Push (Required — Stage 02 gate and Stage 06 only)

After the commit decision (including the already-clean success path), sync and push **each
submodule with local commits ahead of its pushed base first**, then the parent repo — same set
identified in "With Submodules" above:

1. For each such submodule, `cd` into it and run steps 2-4 below inside it before doing the same
   for the parent repo.
2. `git pull --rebase origin <branch>` — if the remote branch does not exist yet, continue to push
   (new branch path). On conflicts: resolve, `git add <files>`, `git rebase --continue`, repeat; if
   unresolvable, stop and report. In `--yolo`, never auto-resolve: `git rebase --abort` and stop.
3. Push: first push `git push -u origin <branch>`; subsequent `git push origin <branch>`.
4. Push failure → if the output is git hook output (pre-push, husky, lefthook), run the Hook
   Failure Loop in [git-hooks.md](git-hooks.md) and retry from step 2; any other push failure →
   stop and report the exact error.

Repos with no submodules just run steps 2-4 once, against the parent repo — this is the original,
unchanged single-repo behavior.

The stage must leave its commit(s) available on the remote feature branch (and, for every affected
submodule, its own remote branch too).

## Reporting and Failure Handling

Report resulting commits (hash + subject) and the pushed branch. If nothing needed committing,
report the Stage 03 commits instead — never report "no commit" as a failure. A failed commit that
was actually needed, a failed push, or an unresolved rebase is a failure for the stage — once the Hook Failure Loop has
exhausted its circuit breaker, or the failure was not hook output; a skipped
commit on an already-clean tree is not.
For an initialized run, emit `run_failed` with `reason.code: "git_error"` and a composed bounded
summary before this hard stop, using the shared JSON stdin invocation. Return that terminal
status to the calling stage so it does not emit a second failure or any success boundary.
The exact git error stays in the human diagnostic, never in the event payload. Event write
failure stops instrumentation explicitly; do not try to continue or claim completion.

## Scratch Must Already Be Ignored

Staging by explicit path (above) keeps run scratch out of the feature commit as a second line of
defence; the ignore rules below are the first. Stage 01 guarantees
`.superpowers/` in superpowers mode may be git-ignored if needed. The relocated `ticket.md`
inside the artifact folder is **not** scratch and is committed with the artifacts.
`.speckit/` must also be git-ignored in source and worktree for both providers; check that event
history, discovery records, and locks are not staged before committing.