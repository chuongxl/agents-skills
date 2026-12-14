# Stage 06: Clean / Commit / Push / PR / Complete (Provider-Agnostic)

Load right after Stage 05 hands off (whether it ran or was skipped). Final stage of the pipeline.

At actual entry or re-entry emit `{type: "stage_started", stage: "06-finish"}` using the shared
JSON stdin invocation, not on context-only resume.

## Existing PR routing (`--pr-fix` only)

Load [../pr-fix/stage-06-finish.md](../pr-fix/stage-06-finish.md). Follow its procedure
after shared cleanup (step 1): it reuses step 2's staging and commit procedure but replaces the
feature push (step 2 item 4), step 3 and the feature-specific final report.

## 1. Clean (only if Stage 05 launched something)

If Stage 05 was skipped, go straight to step 2. Otherwise, run the generated `verify-<app>`
skill's own Cleanup step now: tear down only what it launched (kill by tracked PID/handle, never
by process name). Evidence artifacts are never deleted by this step — they stay wherever
`verify-<app>` named them in its Evidence section. A cleanup that fails to find what it expects to
tear down is a warning, not a stop — log it and continue.

## 2. Mark Spec Completed + Final Commit (both modes)

After verification (or its skip) is settled, do the run's last commit and its only feature push.

1. Update the active spec (`specs/<feature_folder>/spec.md`): set the status field to `completed`
   or add `Status: completed`.
2. Stage the spec path plus, only when Stage 05 ran, every `.agents/skills/verify-<app>/` skill
   file and feature-map change present in the worktree — whichever Stage 05 pass of this run wrote
   it, because a later pass may reuse the map and skip the update call — never the run's
   evidence/screenshots. When there are no such changes, stage the spec alone and log why.
3. Make **one** commit, using [../shared/commit.md](../shared/commit.md): the message is
   `chore(spec): mark <artifact_id> completed`, or
   `chore(verify-<app>): update verification for <artifact_id>` when the commit contains only
   verification artifacts and the spec was already completed. List the other staged paths in the
   body. Use the shared conditional-commit rule if there is nothing to commit.
4. Push once: sync and push the feature branch per shared/commit.md "Branch Sync + Push". Verify
   the remote branch carries the Stage 03/04 commits **and** this final commit. This is the run's
   only **implementation** push — the Stage 02 gate already pushed the spec/plan checkpoint, and
   the Stage 06 `pr-publish` step is a gate that never pushes.

Submodules: this push covers the parent and every submodule with local commits ahead of its pushed
base, in the order [../shared/submodules.md](../shared/submodules.md) §3 requires.

## 3. Open the Pull Request (both providers)

**Runs only after ALL of the above have succeeded** (human approval or YOLO auto-approve, the
implementation commit, verification when enabled, and the final commit and its verified push).
Never run in Stage 03, never before approval, never to commit or push code. The step is non-blocking: a failure is
logged and does not affect pipeline success. No PR is required to complete the pipeline.

### Authorization

Opening a PR publishes the branch and its diff to everyone with repository access, notifies
watchers, and triggers CI and bots. The implementation-approval gate covers the implementation
only — it is not an authorization to publish.

- **Default mode** — ask once, after the final push and before any PR command.
  Immediately before the ask emit `gate_waiting` with `stage: "06-finish"` and
  `gate: "pr-publish"`; immediately after the response emit `gate_answered` with the same
  stage/gate and no answer text. Show the branch, the base branch, the title, and the full body
  that would be published, and state whether `ticket.md` (Jira content) is part of the branch.
  Options: `Open PR for review` / `Skip PR`.
  `Skip PR` → log the skip, create nothing, emit no `pr_opened`, and continue; the pipeline still
  succeeds.
- **YOLO mode** — open the PR for review with no wait. `--yolo` is the explicit authorization for
  this: say so in the invocation output and in the Final Report.

### Procedure (both providers, both modes)

1. Resolve the PR base: the Stage 01 `base_branch` when it exists on `origin`
   (`git ls-remote --exit-code --heads origin <base_branch>`), because the feature branch was cut
   from it and a different base would pull unrelated commits into the PR. Otherwise fall back to
   the repository default branch (`gh repo view --json defaultBranchRef`).
2. Skip, and log why, when `gh` is missing or unauthenticated, the branch has no remote, or the
   branch equals the resolved base.
3. Look up an existing PR for the pushed branch (`gh pr list --head <branch> --state open
   --json url`). If one exists, reuse its URL, refresh its body from the file built in step 4
   (`gh pr edit <url> --body-file <f>`; failure is a warning), and leave its review status
   unchanged. Do not create another.
4. Otherwise create a PR **ready for review** against the resolved base with
   `gh pr create --base <base> --head <branch> --title <t> --body-file <f>`. Title:
   the implementation commit subject, or `feat(<artifact_id>): <spec summary>` when that subject
   is not a conventional-commit line. Body, written to a file under the run's temp directory:
   - **Why**: the requirement summary, and in `--issue` mode only the ticket key, the ticket link and
     the one-line title. For a GitHub issue add a `Closes #<n>` line (`Closes <owner>/<repo>#<n>` when
     the PR is in another repository). Never paste the ticket description, comments, attachments or
     customer data into the body: the full snapshot is `ticket.md` in the branch (when it is
     committed), and the PR must not republish it somewhere with a wider audience.
   - **What changed**: a short summary from the spec, and the spec path.
   - **Quality evidence**: `speckit-code-review` status; the Stage 03 `checks` list (name and
     result, `pre-existing` and `skipped` ones marked); the verification outcome with the Stage 05
     criteria table (criterion, verdict, evidence pointer) and any `unverifiable` criteria. When
     verification is `unavailable`, open the body with "UNVERIFIED: <reason>"; when skipped, say
     so.
   - **Authorization**: in YOLO, "opened under `--yolo` authorization".
   - Known limits the spec or plan records.

   Never merge, never push to the default branch, never force-push.

Once an actual absolute HTTPS PR URL is confirmed from creation or a verified existing PR
lookup, emit `{type: "pr_opened", pr_url: <confirmed URL>}`. Pass the URL as data via an argument
vector to the Node wrapper. Never interpolate it into code, emit a placeholder, infer a PR from a
planned action, or repeat an already-recorded URL on resume. Report the PR URL in the Final
Report; report a `Skip PR` decision as "no PR opened".

### Submodules

After the parent repo, repeat the Procedure for each submodule with commits ahead of its base
branch (the same set pushed in step 2 item 4, order per [../shared/submodules.md](../shared/submodules.md)
§3), using that submodule's own remote
(`git -C <path> remote get-url origin`). A non-GitHub host, or `gh` missing/unauthenticated,
reports `PR not created for <repo>: <reason>` and continues. Each repo is authorized by the same
single `pr-publish` answer (default mode: show every repo's branch/base/title/body in that one
ask). One repo's failure never stops another's attempt. Record the outcome per repo
(`created` / `already existed` / `skipped: <reason>`).

## Failure Handling

- A spec status update that cannot be written, or a final commit/push that was actually needed
  failing, is a hard stop: emit one `run_failed` (`crashed` for the spec-file write, `git_error`
  for commit/push per shared/commit.md) and report the exact error — never claim pipeline success
  without the completion commit. shared/commit.md owns the event for its own failures; do not
  duplicate it.
- PR creation failures are per-repo non-blocking — never a stage-level stop.

## Final Report

At completion report: resolved provider, `speckit-code-review` final status (`pass`),
verification outcome (`verification: skipped`, `passed` or `unavailable`, plus
`investigate_loops: N` if Stage 05 looped at least once; in YOLO, `passed` means auto-assessed clean against the spec, not human-confirmed; list any
`unverifiable` criteria),
the implementation commit(s) (from Stage 04), the final commit hash (spec completion, plus verification artifacts when
present), the pushed branch, and per-repo PR outcomes (URL, "already existed", or "no
PR opened" when the human skipped the `pr-publish` gate or creation failed). In YOLO mode, state
that the PR was opened under `--yolo` authorization rather than a human `pr-publish` approval.
In `--issue` mode, update the execution report first (Stage 01 §7).
Only after all required commits, the spec completion push, and execution-report updates
succeed, emit `{type: "stage_finished", stage: "06-finish"}`, then `{type: "run_completed"}`.
Check each write before the next action and before the final success report.
