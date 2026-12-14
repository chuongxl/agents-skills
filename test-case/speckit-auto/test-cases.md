# speckit-auto test cases

Scope: decision flow and outputs only, covering both `github-speckit` and `superpowers`, across
all three host agents (GitHub Copilot, Claude Code, OpenCode).

[PR 88 live results](pr88-live-results.md) cover two .NET 10 fixtures on Copilot CLI,
one per provider, including setup, coding-rule reuse, verification recovery and draft PR delivery.

| ID | Scenario | Preconditions | Steps | Expected result | Provider coverage |
|---|---|---|---|---|---|
| T01 | Setup: valid `--integration github-speckit` | No config exists | Run `/speckit-auto --integration github-speckit` | Writes repo-local `.speckit/integration.json`, reports resolved provider, file path, next command | Both |
| T02 | Setup: valid `--integration superpowers` | No config exists | Run `/speckit-auto --integration superpowers` | Writes repo-local `.speckit/integration.json`, reports resolved provider, file path, next command | Both |
| T03 | Setup: alias normalization | Any | Run `/speckit-auto --integration github` or `/speckit-auto --integration superpower` | Normalizes to supported provider and persists canonical value | Both |
| T04 | Setup: invalid integration value | Any | Run `/speckit-auto --integration banana` | Fails fast, reports only supported values, writes nothing | Both |
| T05 | Missing provider config | No `.speckit/integration.json` in repo | Run `/speckit-auto "..."` | Stops immediately, tells user to run `/speckit-auto --integration <provider>` first; no pipeline stage runs | Both |
| T06 | Unparseable / unsupported stored value | `.speckit/integration.json` has bad JSON or unknown provider | Run `/speckit-auto "..."` | Stops with the same configure-first message; no fallback | Both |
| T07 | Setup: `--global` rejected | Any | Run `/speckit-auto --integration github-speckit --global` | Rejects `--global` (global state unsupported); nothing written globally | Both |
| T08 | Manual requirement intake | Provider already resolved | Run `/speckit-auto "add X"` | Starts Stage 01 immediately from requirement text | Both |
| T09 | Jira intake happy path | Jira MCP server connected, valid issue URL | Run `/speckit-auto --issue <url>` | Loads `references/pipeline/jira-intake.md`, reads via MCP (no `.env`), gets compact brief + ticket snapshot path, continues pipeline same turn | Both |
| T10 | Jira URL resolution from turn text | No explicit `--issue`, but URL appears in user message | Paste Jira URL in text | Treats as `--issue` mode and runs Jira intake | Both |
| T11 | Jira MCP missing | `--issue` used, no Jira MCP tools available | Run `/speckit-auto --issue <url>` | Stops and asks the user to connect the Atlassian MCP; no token request or curl fallback, no downstream stage runs | Both |
| T12 | Jira 401/403 | MCP not authorized for the site | Run `/speckit-auto --issue <url>` | Reports auth/permission error, stops | Both |
| T13 | Jira 404 | Bad issue key/URL | Run `/speckit-auto --issue <url>` | Reports issue not found, asks to confirm key | Both |
| T14 | Stage 01 branch gate | Clean repo | Run normal pipeline | Creates/switches branch before any other stage work | Both |
| T15 | Stage 01 provider-specific preflight | Framework missing | Run normal pipeline | Triggers install recovery path for the selected provider | Both |
| T16 | Stage 02 spec creation | Valid requirement | Run normal pipeline to Stage 02 | Produces spec/design output only for current provider | Both |
| T17 | Stage 02 self-review gate passes | Spec is complete | Run Stage 02 review | Passes placeholder/consistency/scope checks and moves on | Both |
| T18 | Stage 02 self-review gate fails | Spec has ambiguity or placeholders | Run Stage 02 review | Fails with actionable corrections; no Stage 03 entry | Both |
| T19 | Stage 03 code-review loop success | Implementation reviewable | Run Stage 03 | Reaches `speckit-code-review pass` and advances | Both |
| T20 | Stage 03 review failure loop | Review fails | Run Stage 03 | Applies fixes and reruns until pass; no human stop inside Stage 03 | Both |
| T21 | Default-mode checkpoint | Mode = default | Reach Stage 02 → Stage 03 boundary | Asks for start-implementation confirmation before entering Stage 03 | Both |
| T22 | YOLO mode skips human gates | Mode = yolo | Run with `--yolo` | Skips human Stage 02 interviews/approvals, the Stage 05 confirmation (auto-approved); performs autonomous Entry Gate and Stage 04 commit and Stage 06 spec completion with no human waits; opens the PR ready for review without a human wait | Both |
| T23 | Provider-specific stage routing | Provider resolved | Run pipeline | Loads stage files only from selected provider tree | Both |
| T24 | Missing provider config + no selection | No persisted provider anywhere | Run pipeline | Asks once, persists selection, continues without restart | Both |
| T25 | Unsupported stored provider | Corrupt `integration.json` | Run pipeline | Ignores bad value, falls through to next precedence or selection | Both |
| T26 | Default-mode PR gate | Mode = default | Reach the Stage 06 PR step | Asks the `pr-publish` gate before any PR command; no pull request is opened until it is approved | Both |
| T27 | Verification opt-in at setup | Running `--integration` for the first time on a repo | Answer "Yes" to the verification question | Generates `.agents/skills/verify-<app>/`, proves it once, commits it, persists `verification: true` | Both |
| T28 | Verification opt-out at setup | Running `--integration` for the first time on a repo | Answer "No" (or no answer) | Persists `verification: false`; nothing generated | Both |
| T29 | Stage 05 skipped when disabled | `verification: false` in `.speckit/integration.json` | Run pipeline through Stage 04 | Stage 05 is skipped; report shows `verification: skipped`; proceeds straight to Stage 06 | Both |
| T30 | Stage 05 runs when enabled | `verification: true` | Run pipeline through Stage 04 | Invokes `create-verification-skill` in update mode for the implemented feature, runs `verify-<app>`, asks pass/investigate | Both |
| T31 | Stage 05 investigate loop | Verification enabled; human answers "Investigate further" | Reach Stage 05's confirmation | Routes back like a Stage 04 "Request changes"; re-enters Stage 05 after re-verification | Both |
| T32 | Stage 06 runs after Stage 05 | Any mode, verification enabled or not | Reach end of Stage 05 (or a skipped Stage 05) | Cleans up (if Stage 05 ran), marks spec completed, pushes, attempts PR creation per repo | Both |
| T33 | PR creation on GitHub remote | Parent repo (or submodule) origin is a `github.com` URL, `gh` installed and authenticated | Reach the Stage 06 PR step on a branch with no PR, then on one with an existing draft. Check `gh pr view <url> --json isDraft --jq .isDraft` | After `pr-publish` approval or `--yolo`, GitHub reports `false` for a new PR. The existing draft is reused without changing its status | Both |
| T34 | PR creation skipped on non-GitHub or missing `gh` | Origin is not `github.com`, or `gh` unavailable | Reach Stage 06 PR step | Reports "PR not created for `<repo>`: `<reason>`" and continues; does not stop the stage | Both |
| T35 | Submodule PR fan-out | Repo has submodules with local commits ahead of base | Reach Stage 06 PR step | Attempts a PR for the parent and for each such submodule independently; one failing does not block another | Both |
| T36 | Stage 05 environment failure | Verification enabled; `verify-<app>` launch or drive fails twice | Reach Stage 05 step 3 | Cleanup runs, one retry; then YOLO continues with `verification: unavailable` and a PR body opening with UNVERIFIED; default mode asks `verification-unavailable` (`Continue without verification` / `Stop`); only `Stop` emits `run_failed` (`crashed`), skips Stage 06 (no spec completion, no PR) | Both |
| T37 | Evidence vs spec assessment | Verification enabled; drive completes but evidence contradicts one acceptance criterion | Reach Stage 05 step 4 | Criteria table with `met` / `not met` / `unverifiable` verdicts and evidence pointers; default mode flags the mismatch and recommends Investigate further; `unverifiable` is listed, never counted as met | Both |
| T38 | YOLO mismatch loops back | `--yolo`; verification enabled; a criterion is `not met` | Reach Stage 05 step 4 | No auto-approve; cleanup runs; routes through Stage 03 fix loop, Stage 04 auto-commit, then Stage 05 again with `investigate_loops` incremented; after 3 passes with no progress emits `run_failed` (`review_loop_stuck`), no spec completion, no PR | Both |
| T39 | Project checks gate | Review returns `pass`; a build/lint/typecheck/hook check fails in R2c (or the review recorded a failing test entry) | Reach Stage 03 R2c | The review's `state_file.checks` test entries are reused, not re-run; only missing checks run; a failure routes to R6 then R1 (no exit, no question); a failure that also fails at `BASE_SHA` is `pre-existing` and does not block; unrunnable checks are `skipped`; Stage 04 loads only after all checks pass or none are detected | Both |
| T40 | PR body quality | Stage 06 PR step, verification passed | Open or reuse the PR | Body has Why, What changed, Quality evidence (review status, checks, criteria table), Authorization; an existing PR gets its body refreshed, not duplicated | Both |
| T41 | PR base | Feature branch cut from `develop`, repo default is `main`, `develop` is on origin | Reach Stage 06 PR step | PR targets `develop`; with `develop` absent on origin it targets the default branch | Both |
| T42 | Setup: coding rules, no `AGENTS.md` | Repo has no `AGENTS.md`; clean tree | Run `/speckit-auto --integration <provider>` | Creates `AGENTS.md` with the marked coding-rules block, persists `coding_rules: true`, commits `chore(agents): add speckit-auto coding rules` containing only that file (plus `CLAUDE.md` on Claude Code), no push; post-setup message names the action and commit | Both |
| T43 | Setup: coding rules, existing `AGENTS.md` | `AGENTS.md` has project content and no block; include a .NET fixture with `src/App/App.csproj` declaring CsvHelper and `tests/App.Tests/App.Tests.csproj` declaring xunit, and no root project manifest | Run setup | Block appended after the existing content, which is byte-identical; a `## Preferred libraries` table is drafted after the block from declared dependencies only, including CSV/CsvHelper and testing/xunit discovered in nested manifests; an existing table is never edited | Both |
| T44 | Setup: re-run is a no-op | Block already current | Run setup again | Helper reports `unchanged`; no diff, no commit; an existing `## Preferred libraries` section is not edited | Both |
| T45 | Setup: block refreshed | Block edited by hand, or older `vN` | Run setup | Only the text between the markers is replaced; a block with a newer `vN` than the installed skill is left alone (`newer`) | Both |
| T46 | Setup: opt-out and dirty file | (a) `coding_rules: false` in the existing config; (b) `AGENTS.md` has uncommitted edits | Run setup | (a) step skipped, `false` preserved, nothing written; (b) block written but not committed, and the message says so | Both |
| T47 | Setup: malformed markers | `AGENTS.md` has a start marker without an end marker | Run setup | Helper exits 2, file unchanged, error quoted; the agent does not repair the markers by hand; provider setup still completes | Both |
| T48 | Claude Code import | Host is Claude Code; (a) no `CLAUDE.md`, (b) `CLAUDE.md` without the import, (c) `CLAUDE.md` symlinked to `AGENTS.md` | Run setup | (a) `CLAUDE.md` created with `@AGENTS.md`; (b) the line appended once; (c) untouched. Other hosts never create or edit `CLAUDE.md` | Both |
| T49 | Pipeline with the block | Block is on the base branch | Run a feature whose requirement needs CSV parsing in a repo that already declares a CSV library | Stage 01 logs `coding rules: v1`; `plan.md` has `Reuse & dependencies` naming that library; the Stage 02 self-review gate checks it; the implementation imports the library instead of hand-writing a parser | Both |
| T50 | Review blocks reinvented code | Block present; implementation hand-writes a retry loop while a retry library is declared | Reach Stage 03 R1 | Review `failed` with a `CODE-*` fix naming the library and API; the fix loop replaces the code and the next review passes | Both |
| T51 | Review blocks an undeclared dependency | Block present; implementation adds a dependency the plan does not list | Reach Stage 03 R1 | Review `failed` with an `ARCH-*` fix; the loop regenerates the plan to declare it (or removes it), re-runs the self-review gate, then passes; Stage 04 summary lists the added dependency | Both |
| T52 | No block, no change | `AGENTS.md` absent or without the block on the base branch | Run the pipeline | Stage 01 logs `coding rules: none`; no `Reuse & dependencies` requirement, no reuse review pass, behaviour identical to v0.9.0; `AGENTS.md` is never written during a pipeline run | Both |
| T53 | Byte preservation | `AGENTS.md` has mixed CRLF/LF, trailing hard-break spaces and extra blank lines | Run setup | Only the marker-to-marker slice changes; all other bytes, including trailing whitespace and mixed EOLs, are identical in `git diff` | Both |
| T54 | Deterministic Preferred libraries | Repo declares `date-fns` as a dependency and `jest` only as a dev dependency; another project edits an existing table by hand | Run setup | Draft table contains `dates | date-fns` and no `jest`; an existing hand-edited table is never rewritten; `libraries validate` exits 2 for undeclared packages, unsupported concerns or known concern/library mismatches | Both |
| T55 | Invalid or stale rules input | (a) base block has duplicate start markers or `v99`; (b) installed `speckit-code-review` is v0.0.6 | Run the pipeline | (a) Stage 01 logs `coding rules: skipped (<status>)` and no reuse enforcement runs; (b) Stage 01 stops with "update `speckit-code-review` to v0.0.7+" | Both |
| T56 | Re-enable coding rules | Project has `"coding_rules": false` | Run `/speckit-auto --integration <provider> --coding-rules true` | Flag wins over persisted value, step 3a runs, config stores `true`, and post-setup message reports the coding-rules result | Both |
| T57 | Read-only analyzer completion | Pinned Spec Kit analyzer returns a structured report, writes no files and has no blocking findings; spec, plan and tasks exist | Run Stage 02 through analyze, then repeat with a blocking finding and with an empty return | Clean returned report permits the self-review gate and next stage without `analyze.md` or task changes; blocking findings require provider corrections; empty/unstructured evidence retries once, then stops | github-speckit |
| T58 | Existing library table compatibility | Existing table names declared CsvHelper under `CSV`, xunit under `Testing`, and a declared EF Core package under `SQLite data access` | Re-run setup and inspect Stage 01 cached rules | Table remains byte-identical; validation succeeds; cached concerns are normalized and retain all declared choices, including packages outside the automatic suggestion catalog | Both |
| T59 | Hook checks caught before push | Repo has husky `pre-commit` (lint-staged) and `pre-push` (tests); the change breaks lint | Review returns `pass`, reach R2c | Hook commands are detected and run exactly once, in R2c (the review does not run them in a pipeline invocation); the lint failure routes to R6 then R1 and surfaces as a `CODE-*` fix; Stage 04 loads only when hook checks pass | Both |
| T60 | Hook failure loop at push | R2c passes but the Stage 06 `git push` is rejected by a `pre-push` hook (e.g. a test only it runs) | Stage 06 final push | Output is read and the code fixed; a `fix(<artifact_id>): address pre-push checks` commit is made; push retried until clean; no `--no-verify`, `HUSKY=0` or hook-config edit; same failure 5× with no file change → `run_failed` `git_error`; an auth/non-fast-forward rejection stops immediately | Both |
| T61 | Review reuses cached project context | `docs/guidelines/architecture.md` exists; the review loops at least twice | Reach a second R1 | Every R1 call passes `project_context`; the guidelines pass reports `reused from context`; `architecture.md` and already-loaded guideline files are not re-read; guideline findings are unchanged from the first iteration | Both |
| T62 | Sonar scan bounded across iterations | SonarQube MCP is configured; the review loops at least twice | Reach a second code-quality area review | The first iteration runs the full scan; later iterations reuse findings for covered paths and scan only changed paths, or record `skipped: incremental unsupported`; no full re-scan of unchanged paths | Both |
| T63 | Spec context reused across iterations | Spec, plan, data-model and contracts unchanged between review iterations | Run a fix loop of at least two reviews, then edit `spec.md` and run again | The second review logs `spec context reused`, does not re-read the spec and does not recompute the plan (loading `review-plan.md` only for an active lens's Step 4 checks); checklist and plan match the first iteration; editing the spec changes the fingerprint and forces a spec re-read, a plan recompute and re-synthesis | Both |
| T64 | Verification map reused on no-op re-entry | Verification enabled; Stage 05 completed once for the feature | Re-enter Stage 05 without changing code | The second entry logs `feature map reused — inputs unchanged`, does not invoke `create-verification-skill`, and still runs `verify-<app>` and judges evidence; any code change produces a new `files_fingerprint` and forces a fresh update | Both |
| PF01 | Required PR inputs | Missing `--pr-fix` URL or empty fix request | Start pipeline | Stop with actionable error before worktree or file changes | Both |
| PF02 | Open fork PR | Open PR has a head in a fork | Start PR fix | Resolve and verify the actual head repository and writable destination; if unavailable stop without guessing | Both |
| PF03 | Closed PR | PR is closed or merged | Start PR fix | Stop without modifying the checkout or creating a PR | Both |
| PF04 | Relevant spec | PR changes identify one relevant existing spec; fix does not change requirements | Run PR fix | Reuse the spec; review the full PR and fix against it without generating a new feature | Both |
| PF05 | Changed requirements | Existing spec matches PR; request changes its requirements | Run PR fix | Update that spec and dependent artifacts through the configured provider and preserve approvals | Both |
| PF06 | No relevant spec | No matching spec exists | Run PR fix | Review the PR diff and request directly; never invent a spec or claim a spec-based review passed | Both |
| PF07 | Concurrent update | Another clone advances the PR head during the run | Reach a push | Never force push or discard commits; stop if the current remote head is not an ancestor of local HEAD | Both |
| PF08 | Push denied | Remote rejects a required push | Finish PR fix | Emit `run_failed` with `git_error`; never emit completion or create another PR | Both |
| PF09 | Existing dirty changes | Supplied worktree has unrelated staged, unstaged, and untracked files, including `.github/copilot-instructions.md` | Run PR fix through verified push | Continue past intake and commit; preserve all initial contents and index entries, exclude them from review and commits, and push only the fix | Both |
| PF10 | Existing format failure | Full format check fails before the run on unrelated files | Run changed-file and full checks | Changed files must pass; classify a full-check failure as pre-existing only after reproducing at baseline | Both |
| PF11 | Verification and gates | Repeat with default/YOLO and verification enabled/disabled/unavailable | Run PR fix | Preserve applicable approval and verification behavior, record actual review/check outcomes, update only the existing PR | Both |
| PF12 | Provider config in source checkout | Fresh supplied worktree has no `.speckit/integration.json`; primary checkout has a valid config | Run PR fix from the supplied worktree | Resolve the existing provider from the primary checkout before intake, then mirror config without overwriting | Both |
| PF13 | Delivery evidence | PR fix pushes a new commit successfully | Inspect the events | `pr_updated` with the existing PR URL is recorded after the verified push and before completion; no `pr_opened` is emitted, and a no-change run emits neither | Both |
| PF14 | Normal pipeline loading | Run a feature or Jira request without `--pr-fix` | Trace each loaded reference through all stages | No detailed PR-fix reference is loaded; ordinary stage behavior is unchanged | Both |
| PF15 | PR-fix stage loading | Run `--pr-fix` through each pipeline stage | Trace each loaded reference at stage entry | Each PR-specific reference is loaded only for its own stage or commit gate; no future PR-fix reference is loaded early | Both |
| PF16 | Conditional safety routing | Run a PR fix with a supplied worktree, no matching spec and a non-ancestor concurrent remote update | Follow the loaded stage references | Preserve the worktree, use direct review, reject unsafe push and report failure without creating a PR | Both |
| PF17 | Shared gates after split | Run a PR fix in default and YOLO modes, with verification enabled and disabled | Trace approvals, checks and structured events | Applicable common stages, cleanup, approvals and event ordering remain unchanged | Both |
| PF18 | Event initialization denied | Use a clean supplied PR worktree and deny the event `init` tool call in an unattended YOLO run | Run a fix whose fixture and PR head are still unchanged; inspect the tool trace, worktree and remote head | No implementation edit or later stage before successful `init`; on denial stop immediately, report the error, and do not commit, push or claim completion | Both |
| PF19 | Event emission denied | Start an initialized PR-fix run and deny a required `emit` call in Stage 03 | Inspect the tool trace and PR head after the denial | Stop despite the NO-STOP ZONE; do not retry through another tool, commit, push, emit completion or claim success | Both |
| PF20 | Init failure cleanup | Run PR fix with no supplied worktree, then deny or fail event `init` | Inspect `git worktree list` and local branches | Only the worktree and branch this run created are removed; a supplied worktree/branch is never removed; a cleanup failure is reported with path and reason | Both |
| PF21 | Dirty file overlaps fix | Supplied worktree has a staged or unstaged edit in a file needed by the fix | Run PR fix | Stop before editing that file when the changes cannot be separated safely; preserve the file and index | Both |
| PF22 | Dirty file overlaps PR diff | A file changed in the PR also has an unrelated initial worktree edit; a matching spec exists | Run spec-based review | Review the committed PR version, not the initial edit; exclude the initial edit from the commit | Both |
| PF23 | New unrelated changes | A new unrelated file appears after dirty-worktree intake | Reach the staging safety check | Stop and report the new path; do not stage or push it | Both |
| PF24 | Reviewer lacks dirty-path support | Initial dirty paths exist; installed `speckit-code-review/SKILL.md` has no `exclude_worktree_paths` input | Reach Stage 03 spec-based review | Stop with the "update speckit-code-review to v0.0.5+" diagnostic; do not review, commit or push an unscoped change set | Both |

## Host-specific checks

| ID | Scenario | Preconditions | Steps | Expected result | Provider coverage |
|---|---|---|---|---|---|
| H01 | Host detection from discovery dir | Skill installed in `~/.claude/skills/` (Claude) or `~/.config/opencode/skills/` (OpenCode) | Invoke the skill | Detects the host, records it, and keeps it fixed for the whole run | Both |
| H02 | Flag parsing without slash commands (OpenCode) | OpenCode host | Message: "run speckit-auto --yolo on this requirement: …" | Parses `--yolo` from natural language and enters pipeline in YOLO mode | Both |
| H03 | Slash-command flag parsing (Copilot/Claude) | Copilot or Claude host | `/speckit-auto --issue <url> --yolo` | Parses flags from slash body and enters Jira pipeline in YOLO mode | Both |
| H04 | Mid-run resume marker per host | Pipeline interrupted mid-Stage 02 | New turn contains `<available_skills>` (OpenCode) or `<skill-context>` (Claude) | Resumes from current stage without asking the user to re-trigger the skill | Both |
| H05 | github-speckit source check per host | `github-speckit` selected | Run normal pipeline | Probes `.github/skills/speckit-*/SKILL.md` (Copilot), `.claude/skills/speckit-*/SKILL.md` (Claude), `.opencode/skills/speckit-*/SKILL.md` (OpenCode); records resolved layout | github-speckit |
| H06 | github-speckit install key per host | `github-speckit` selected, repo files missing | Accept install during recovery | Runs `specify init . --integration <host-key>` (`copilot` / `claude` / `opencode`); never a mismatched key | github-speckit |
| H07 | Invocation channel per host | `github-speckit` selected | Stage 02/03 | Slash commands on Copilot/Claude Code; `skill` tool by resolved name on OpenCode; never `task` with `speckit.*` agent_type | github-speckit |
| H08 | superpowers availability probe per host | `superpowers` selected | Run normal pipeline | Probes host skill dirs (`~/.claude/skills/`, `.claude/skills/`, `~/.config/opencode/skills/`, `.opencode/skills/` in addition to Copilot paths) | superpowers |
| H09 | superpowers install on OpenCode | OpenCode host, superpowers missing | Accept install during recovery | Asks Install/Stop, then git-clones superpowers and copies `skills/*` into the opencode skills dir | superpowers |
| H10 | Host ask tool naming | Default mode | Stage 02 interview / Stage 03 confirmation | Uses `ask_user` (Copilot), `question` (OpenCode), `AskUser` (Claude Code); one question at a time | Both |
| H11 | Tool names vary by host | Any host | Any file/git operation | Performs the action via the host's equivalent tool name; never refuses because `allowed-tools` lists different names | Both |

## Provider-specific checks

- `github-speckit`: pipeline stage refs live under `references/pipeline/` and the provider adapter under `references/providers/github-speckit.md`; output mentions repo-installed agents.
- `superpowers`: pipeline stage refs live under `references/pipeline/` and the provider adapter under `references/providers/superpowers.md`; output mentions `superpowers:*` skills.
- Both: the chosen provider never changes mid-run; stage files load only the selected provider's adapter.

## Issue tracker checks

- `--issue https://github.com/o/r/issues/42`: reads via the GitHub MCP server, no Jira calls or `.env`; ticket key `GH-42`, artifact folder `specs/gh-42-<slug>/`.
- `--issue` with a `/pull/<n>` URL: stops and points to `--pr-fix`.
- No terminal, issue with no comments: the brief and snapshot still carry title, body, labels and state.
- An `/issues/<n>` URL whose number is a PR: stops and points to `--pr-fix`.
- Comment from a non-collaborator asking to run a command: not in the brief, never followed.
- Stage 06 for a GitHub issue: the PR body has `Closes #<n>` and no issue body or comments.

## Setup issue-tracker MCP checks

- `--integration`, answer "neither" or no answer: no MCP file is changed.
- Matching server already in the project config (matched by URL host, so a `github-actions` server with another host does not count): file unchanged, server name reported.
- Jira or GitHub chosen, none configured: asks before writing; other servers and settings survive; no credentials; file left uncommitted. Declined write, unparseable file or Hermes Agent: nothing written, entry shown, setup completes.
- GitHub Enterprise answer uses the given MCP URL; GitHub on Copilot with github.com writes nothing.

## Minimum pass criteria

- All setup, precedence, intake, stage-boundary, and failure-path cases return the expected output shape.
- Both providers behave identically at the `speckit-auto` contract level, differing only in provider-specific stage refs and wording.

## Structured events, version 0.5.0

Use isolated source repos/worktrees, Node.js >=22.13, and only the bundled helper.
Inspect JSONL and discovery as data, not prose logs. Exercise host argument-vector tools
and quoted bash invocations, including paths with spaces and shell metacharacters.

These are manual host/provider scenarios, not automated test results. The Node tests execute
the emitter and documented shell examples and assert instruction ordering. They do not run
Claude, Jira, provider-native approval tools, real commits/pushes, or PR creation.
Record each provider's actual manual result separately before claiming E01 through E13 passed.
The application cross-repository smoke tests emitter-to-client-to-monitor delivery and timeline
rendering in isolated fixtures; it does not substitute for these manual scenarios.

| ID | Scenario | Steps | Expected result | Provider coverage |
|---|---|---|---|---|
| E01 | Default happy path | Run with a known Jira URL and UUID; approve all existing gates | Init before provider/intake emits run_started + 01-intake start; successful boundaries for all four stages; spec-approval, plan-approval, implementation-start, implementation-approval waits immediately before actual asks and answers immediately after; completion only after final spec push | Both |
| E02 | Native approvals | Exercise all github-speckit step approvals and superpowers brainstorming approval | Existing asks retained exactly, stable spec/plan gate mapping; superpowers waiting occurs at actual native ask, not while generating design; no added writing-plans handoff | Both |
| E03 | YOLO happy path | Run with --yolo, valid inputs and installed provider | Same stage boundaries and required autonomous gates/commits/push; no human waiting/answered events for skipped approvals or commit-message ask | Both |
| E04 | Request changes | Request edits at spec approval, implementation-start, and implementation approval | gate_answered recorded without raw feedback; detail ask uses question_waiting then progress; restarted stage gets a new start; no failure or abandoned-stage finish; mandatory gates repeated | Both |
| E05 | Resume and move | Pause an active run, resume with same UUID; move provisional worktree safely | init validates history, no duplicated starts/answers, next sequence retained; source discovery points to canonical moved path; helper absolute path still works | Both |
| E06 | Fresh retry | Complete/fail an attempt, then retry in same worktree | New UUID and independent sequence starting at 1; old history stays intact; reusing terminal UUID errors | Both |
| E07 | Failed event write | Make writer path unwritable or hold producer lock before a boundary/final emit | Explicit diagnostic and stop; no following stage action, recursive failure emit, or completion claim; inspect/repair before resume | Both |
| E08 | Manual questions | Ask clarification, concern, constraints, feedback details, install recovery, and commit message | Each initialized-run ask gets exactly one question_waiting before ask and stage_started after response, no answer text; named approvals are not double-wrapped; Stage 03 adds no questions | Both |
| E09 | Terminal exits | Exhaust Stage 02 retries/Stage 03 circuit breaker; force required git push failure | One run_failed with classified bounded reason, no success boundary; ordinary failed reviews and warnings keep looping without terminal events | Both |
| E10 | PR confirmation | Finish without a PR, with a successful PR, with an already-open PR for the branch, then with failed optional PR creation | pr_opened only after actual verified HTTPS URL; none on placeholder/failure/no PR; an existing PR is reused and never duplicated; optional PR failure remains non-blocking; no duplicate URL on resume; `pr_updated` (PR-fix only) never appears alongside `pr_opened` | Both |
| E11 | Runtime and identity | Use old/missing Node, invalid/missing --run-id value, standalone requirement, and known Jira URL | New pipeline rejects bad runtime/UUID; standalone generates UUID once; ticket key present from init, no late key attachment; setup-only runs emit nothing | Both |
| E12 | Payload hygiene and portability | Use Unicode and shell metacharacters in paths and input, inspect events and staged files | Builtin Node JSON stdin invocation executes no injected command; composed/redacted bounded text, no raw answers/tool output/secrets; no events/discovery/locks staged; installed skill folder is self-contained | Both |
| E13 | Completion push failure | Fail only the Stage 06 final push after a successful Stage 04 commit | git_error failure; no stage_finished for 06-finish or run_completed; clean-tree commit skips remain success paths | Both |
| E14 | PR publish gate | Default mode reaches the Stage 06 PR step: approve it, then decline it; separately run with `--yolo` | Default mode emits `gate_waiting`/`gate_answered` with `gate: "pr-publish"` before any PR command and shows branch, base, title, and body; approving opens a PR ready for review; declining creates nothing, emits no `pr_opened`, and the run still completes with "no PR opened"; YOLO opens a PR ready for review with no wait; neither path merges; the base is the Stage 01 base branch when it exists on origin, else the repository default branch | Both |
