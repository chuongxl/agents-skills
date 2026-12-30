# factory-loop E2E results — chuongxl/agent-demo

Date: 2026-12-29
Target: `chuongxl/agent-demo` (`main` at `4932878`, 6 open PRs: #20, #19, #18, #17, #13, #11)
Harness: OpenCode v2.5.1 (`opencode run` with the skill installed in a temporary clone), `gh` 2.105.0
authenticated as `chuongxl`, `jq` 1.7.1.

## Scope and method

- Created the manual test cases first in [test-cases.md](test-cases.md).
- Ran the bundled triage script live against `agent-demo`, and with a stub `gh` for verdict and
  failure cases.
- Ran the skill's real setup and individual passes through OpenCode against `agent-demo`.
- **Jira was mocked.** No live Jira MCP server was available in this environment, so a local stdio
  MCP server backed by a JSON state file was configured as the `jira` MCP server for OpenCode. It
  exposed project/issue read, search, comment, and update tools and logged writes.
- **No GitHub writes, code commits, pushes, or PR merges were made.** The live repository was used
  read-only; implementation/PR-fix write paths were not executed.
- The Jira mock's JQL filter is minimal (project/status/label), so it returned recent tickets for
  stale-ticket queries; the skill's own staleness handling was still visible in its report.

## Results

### Setup and auth

| Case | Result | Notes |
|---|---|---|
| FL-S01 Missing setup inputs | Not exercised | Setup was invoked with supplied arguments. |
| FL-S02 GitHub auth valid | Pass | `gh auth status` and `gh repo view` verified without echoing the token. |
| FL-S03 GitHub auth missing | Not exercised | Did not modify local keyring/auth. |
| FL-S04 Jira MCP missing or unauthorized | Pass | Without a Jira MCP server the skill asked to connect/authenticate and stopped before the loop. With the mock MCP server configured, it read project `AD` and an issue and continued. |
| FL-S05 Companion skills check | Pass (availability) | All four required skills were found; missing-skill branch not simulated. |
| FL-S06 Stack detection | Pass | Read `AGENTS.md`, `CLAUDE.md`, `README.md`, `package.json`, CI, and recorded Node 24/npm/Next.js/Vitest/PostgreSQL commands. |
| FL-S07 Agent mode | Pass | With `agents=agent-dev-001,agent-dev-002` and `assign_labels=yolo,{agent}`, chose AD-21, applied `yolo` + `agent-dev-001`, and moved it to In Progress in mock Jira. |
| FL-S08 Self mode | Pass | With empty `agents`, no labels/assignee/mentions were added; selected AD-21 and moved it to In Progress. |
| FL-S09 First-run confirmation | Pass | Setup stopped at the confirmation gate and restated inputs, modes, stacks, and the five tasks. |
| FL-S10 Never merge / write verification | Pass (instructional) | No GitHub/Jira writes occurred during read-only cases; mock Jira writes followed reads. No merge path exists in the skill. |

### Triage script

Live output on `agent-demo` after the fixes produced 6 valid JSON lines with `pr`, `headSha`,
`headAt`, `base`, `stacked`, `mergeable`, `draft`, `review`, `follow`, `fixMention`:

- #20 and #19: unreviewed, `stacked: true`.
- #18 and #17: unreviewed on `main`.
- #13: verdict `OK` at head `14d10e3`, but `mergeable: CONFLICTING` (issue below).
- #11: verdict `OK` at head `aff5d03`, with a stale `fixMention` dated 2026-10-08.

| Case | Result | Notes |
|---|---|---|
| FL-T01 Missing repo | Pass | Exits 2 with usage. |
| FL-T02 Live output shape | Pass after fix | 6 lines, all valid JSON, stderr separate from stdout. |
| FL-T03 OK verdict | Pass | Stub and live (#13, #11). |
| FL-T04 CHANGES verdict | Pass | Stub. |
| FL-T05 FAILED verdict | Pass after fix | Now detects `Review failed` and `spawn ... ENOENT`. |
| FL-T06 No review / old head | Pass | `review: null`, head fields allow 1h fallback. |
| FL-T07 Custom markers | Pass | Only matches when passed as second arg. |
| FL-T08 Follow / fix mention | Pass | Stub; follow agent and fix text extracted. |
| FL-T09 Malformed follow | Pass | Emits `follow.agent: null` instead of dropping the PR. |
| FL-T10 Error handling | Failed → fixed | Pre-fix: PR view failure silently omitted the PR; comments failure emitted nothing and still exited 0. Now emits error JSON and exits non-zero. |
| FL-T11 Self-test | Pass | `bash scripts/test-triage-prs.sh` now covers verdicts, stale, fields, custom marker, and error paths. |
| FL-T12 Stale review | Failed → fixed | Pre-fix script did not compare `review.sha` to head. Now emits `review.stale`. |
| FL-T13 Stacked / conflict | Failed → fixed | Pre-fix script had no base/mergeable data; OK + conflicts on PR #13 was treated as ready. Now emits `base`, `stacked`, `mergeable`, `draft`. |

### Loop passes (mock Jira, live read-only GitHub)

| Case | Result | Notes |
|---|---|---|
| FL-L01 Readiness answered | Pass | AD-23: read readiness comment, answered from `AGENTS.md`, added comment, removed label. |
| FL-L02 Readiness product decision | Not exercised | No case requiring user decision. |
| FL-L03 Readiness description conflict | Not exercised | No conflict fixture. |
| FL-L04 Stale readiness label | Not exercised | No stale-label fixture. |
| FL-L05 PR OK | Pass (analysis) | Dry-run correctly reported #11 and #13 as OK candidates; pre-fix missed #13 conflicts. |
| FL-L06 PR CHANGES agent mode | Partially exercised | Decision logic checked via dry-run/stub; no live `@agent fix` comment posted. |
| FL-L07 PR CHANGES self mode | Partially exercised | Skill now says fix directly; no live code fix executed. |
| FL-L08 Failed / unreviewed self-review | Partially exercised | Dry-run identified #17/#18 review needs and #19/#20 blocked stacked bases; no review comments posted. |
| FL-L09 Stuck fix timeout | Not exercised live | No edits/pushes; stale fixMention rule added from #11 fixture. |
| FL-L10 CI noise ignored | Pass (analysis) | Dry-run recognized Actions billing/Vercel infra failures on open PRs. |
| FL-L11 Stuck tickets | Pass | Listed In Progress tickets for user validation, marked open-PR status, changed no status. |
| FL-L12 Post-merge covered | Pass | PR #16 (AD-20) checked against `main`; mock Jira AD-20 moved to Done. |
| FL-L13 Post-merge gaps / no link | Not exercised | No missing-link/gap fixture. |
| FL-L14 Open-PR limit | Pass | 6 open PRs > `max_open_prs=5`: started no work and said why. |
| FL-L15 Agent assignment | Pass | Chose AD-21, skipped blank AD-22, applied `yolo,agent-dev-001`, moved to In Progress. |
| FL-L16 Self implement ticket | Partial | Self selection/transition/no-labels passed; code implementation, verification skill, and PR open not executed to avoid GitHub/repo mutation. |
| FL-L17 Report | Pass (partial) | Reports include open PR count, actions, not-checked, questions; runtime scheduling not exercised. |

### Platform/docs

| Case | Result | Notes |
|---|---|---|
| FL-P01 Validator | Pass | `python3 tools/validate_skills.py` after fixes. |
| FL-P02 Shell syntax | Pass | `bash -n` on both scripts. |
| FL-P03 OpenCode command template | Pass (inspection) | Template loads skill with `$ARGUMENTS`, asks setup questions, confirms, explains self mode and one-pass fallback. |
| FL-P04 README dependencies | Pass | Required companion skills and optional ticketpilot.dev documented. |
| FL-P05 Host portability | OpenCode only | Not verified on Copilot/Claude/Hermes/Antigravity. |

## Write-side live E2E (approved follow-up)

After approval, the GitHub write paths were executed on a disposable branch/PR in `agent-demo`
using the mock Jira MCP server. A commit dated `2026-12-28T21:00:00Z` (more than 1h old) let the
review path run immediately. PR #21 (`test: factory-loop write E2E smoke`) was created from
`main` with one fixture file and a "Do not merge" body.

| Write path | Result | Evidence |
|---|---|---|
| Self-review of unreviewed PR | Pass | Self-mode pass 2/3 saw `review: null` and old head, ran direct diff review, ignored the Actions billing failure, posted `<!-- factory-loop-review sha=e91040f -->` with `No blocking issues` and the required marker. Triage then returned `verdict: OK`, `stale: false`. |
| Agent-mode `CHANGES` mention | Pass | Seeded a current `Changes requested` marker comment on `e91040f`; with agents `agent-dev-001,agent-dev-002` and no active Jira tickets, the skill searched mock Jira, chose `agent-dev-001`, and posted `@agent-dev-001 fix the issues in the comment <url>` from `chuongxl`. |
| Self-mode `CHANGES` fix and push | Pass | In self mode the skill ran triage (`verdict: CHANGES`), created `.worktrees/pr-21`, updated `fixtures/factory-loop-e2e-smoke.txt` to `fixed-by-factory-loop`, committed `0dc7252`, pushed to the PR branch, verified remote content, and removed the worktree. No merge, no Jira write. |
| Stale review after fix push | Pass | Triage after `0dc7252` returned `headSha: 0dc7252`, `review.sha: e91040f`, `stale: true`, and the older `fixMention` timestamp. |
| Checks during self-fix | Partial | Skill ran `git diff --check` and fixture content checks; it explicitly skipped `lint`/`typecheck`/tests/build because the temp checkout had no `node_modules`, used Node 22 instead of 24, and had no test DB. Accepted risk for a one-line fixture, but full repo checks were not exercised. |
| Cleanup | Pass | Deleted the 3 test comments, closed PR #21, deleted the remote and local branch; open PRs returned to the original 6 (#11, #13, #17, #18, #19, #20). |

Observation: the disposable PR body said "Do not merge", but the skill still reviewed it because
there is no do-not-merge opt-out heuristic (recorded as issue 18). The same skill version was
used for self-review after the fixes; no new code changes were required from the write-side run.

## Bugs and issues recorded

1. **Triage silently dropped unreadable PRs** (high) — `gh pr view` failure hit `continue`; comments API failure emitted no line and exited 0. Fixed with explicit error JSON + non-zero exit.
2. **Triage lacked mergeability/base data** (high) — PR #13 had current `OK` review but `CONFLICTING`; the skill would have called it ready to merge. Fixed with `base`, `stacked`, `mergeable`, `draft` fields and block-first decision rules.
3. **No stale review detection** (high) — script selected latest marker review regardless of commit, and skill had no stale rule. Fixed with `review.stale` and explicit stale handling.
4. **`PENDING_OR_CLAIM` had no rule** (high) — self-review comments without verdict wording looped back as pending, and incomplete/failed agent reviews missed detection. Fixed by requiring verdict wording, adding pending/claim timeout handling, and broadening `FAILED` to `Review failed|ENOENT`.
5. **Stale `fixMention` could trigger takeover logic** (medium) — PR #11 had an Oct 8 mention after Oct 16 commits. Fixed by comparing `headAt` with comment timestamps.
6. **Wait rule needed current follow/fix mention** (medium) — explicit comparison added so old follow/fix comments do not pause work after new commits.
7. **Jira setup failure stopping point was implicit** (medium) — now explicitly stops setup and blocks the confirmation gate on failed GitHub/Jira/skill/tool checks.
8. **Pass 1 could pick readiness-blocked tickets** (medium) — pass 1 now skips tickets still carrying `readiness_label`.
9. **"Newly merged" had no definition/state** (medium) — defined as merged since previous pass; first pass uses since setup/user-provided time; optional persisted timestamp mentioned. Residual: runtimes without persistent state must still supply or remember the window.
10. **Head field mixed SHA and timestamp** (low) — replaced with `headSha` and `headAt`.
11. **Execution order vs pass numbers confusing** (low) — added explicit execution-order list mapping to historical task numbers.
12. **Explicit empty `agents` still prompted** (low) — setup now skips asking when supplied (including empty).
13. **Setup did not check `gh`/`jq`/script presence** (low) — added to setup checks.
14. **Stack commands could miss service preconditions** (low) — setup now records required services/DB preconditions.
15. **Undefined `assignee` option** (low) — added optional input row and behavior wording.
16. **Review cap counting unclear** (low) — now counts every posted review comment, including blocked short reviews and re-reviews.
17. **Draft PRs were not skipped** (low) — script emits `draft`; skill skips and reports drafts.
18. **No opt-out for explicit do-not-merge/disposable PRs** (low, unresolved) — PR #18/#19/#20 carry "Do not merge"/disposable notes, but the generic skill has no rule to exclude them. Left as documented gap to avoid heuristic text matching.
19. **PR review API comments are not triaged** (low, limitation) — script reads issue comments only, matching the marker workflow used by the skill; reviews submitted through the GitHub Reviews API are not seen.
20. **`gh` 2.105 prints wait-event hints on stderr** (environment note) — stdout JSON stayed clean; callers must not merge stderr into JSON output.

## Fixes applied and re-checked

- `factory-loop/scripts/triage-prs.sh`: error lines + non-zero exit, `headSha`/`headAt`, base/stacked/mergeable/draft, stale reviews, broader FAILED, ordered verdict parsing.
- `factory-loop/scripts/test-triage-prs.sh`: extended stub self-test; passes.
- `factory-loop/SKILL.md`: setup stop conditions and tool checks, execution order, conflict/stacked block rules, stale/pending/claim/failed/no-review rules, verdict wording requirement, current-mention check, draft skip, review cap counting, pass 1 readiness skip, assignee, post-merge window definition.
- `factory-loop/README.md` and root `README.md`: updated script description, optional `assignee`, version `0.1.1`.

Post-fix validation run: `bash factory-loop/scripts/test-triage-prs.sh`, `bash -n` on scripts,
`python3 tools/validate_skills.py`, `python3 tools/test_validate_skills.py`, and live triage on
`agent-demo`.

## Residual risks / not verified

- No live Jira project was used; Jira transitions/comments/assignment verified only against the mock
  MCP server (no assignee field, minimal JQL).
- Live GitHub writes covered self-review comments, agent-fix mentions, and a direct self-mode fix
  push; label/transition writes, actual agent execution, PR creation by the skill, and merges were
  not exercised (merges are forbidden by the skill).
- Self-mode ticket implementation, `speckit-auto --pr-fix`, `speckit-code-review`, verification skill
  execution, and full repo test checks were not run end-to-end.
- Multi-host compatibility (Copilot, Claude, Hermes, Antigravity) and runtime scheduling were not
  tested.
- PR #13 remains `CONFLICTING` on `agent-demo`; the fixed skill reports it as blocked instead of
  ready. The disposable write-test PR/branch/comments were removed.

## Phase 0/1 local validation (state, locks, notifications, PR snapshot)

Added `factory-loop/ROADMAP.md` and implemented Phase 0/1 in `scripts/factory-state.sh`,
`scripts/notify.sh`, and an extended `scripts/triage-prs.sh`. Verified locally:

- `bash factory-loop/scripts/test-factory-state.sh` — init/repo guard, state updates, cursors,
  `once`/`forget` idempotency, lock contention, wrong-owner unlock, lease expiry, dead-writer
  state-lock recovery, parallel update serialization, audit log, dry-run non-mutation.
- `bash factory-loop/scripts/test-notify.sh` — dedupe, failed-send retry, dry-run, missing args.
- `bash factory-loop/scripts/test-triage-prs.sh` — existing verdict/follow/fix/stale/stacked
  cases plus extended fields (`mergeStateStatus`, labels, review decision, reviews, review
  requests, normalized checks, `checksSummary`).
- Live read-only triage on `chuongxl/agent-demo` emitted the extended JSON fields with clean
  stdout.
- `bash -n factory-loop/scripts/*.sh`, `python3 tools/validate_skills.py`, and
  `python3 tools/test_validate_skills.py` passed.

Not exercised in Phase 0/1: real Jira MCP flow through new state/notify wiring, live PR writes
using idempotency keys, opt-in merge/deploy (planned for later phases).
