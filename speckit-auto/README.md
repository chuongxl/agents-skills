# Speckit Auto — Spec-Driven Delivery Pipeline

![Version](https://img.shields.io/badge/version-0.16.4-blue)

**Version**: 0.16.4
**Author**: Alex Nguyen

Give it a requirement, a Jira issue or a GitHub issue. It returns a reviewed, committed, pushed
implementation and, if authorized, opens a pull request ready for review.

## Contents

- [What it does](#what-it-does)
- [The workflow](#the-workflow)
- [Quick start](#quick-start)
- [Invocation reference](#invocation-reference)
- [Default vs YOLO mode](#default-vs-yolo-mode)
- [Providers](#providers)
- [Features](#features)
- [Install and requirements](#install-and-requirements)
- [Structured run events](#structured-run-events)
- [Troubleshooting](#troubleshooting)

## What it does

Most agent runs go straight from a prompt to code, so intent is lost and review is a guess.
Speckit Auto forces the work through a fixed, auditable pipeline:

1. **Write the spec first.** Requirements, plan and tasks are produced and committed before any code.
2. **Implement against the spec.** Every task traces back to an acceptance criterion.
3. **Review until it passes.** `speckit-code-review` uses **full** (spec-aware) mode when a spec is in
   scope and **compact** (lightweight) mode when no spec is in scope (focused diff
   review, no `Business cover`/spec-pass claim). The loop fixes findings and re-reviews until the
   verdict is `pass`.
4. **Publish the PR.** Commit, mark the spec `completed`, make the single implementation push, and open a PR for review if authorized.

| You provide | You get |
|-------------|---------|
| Requirement text | A spec, plan and tasks under `specs/<feature>/`, plus the implementation |
| `--issue <Jira or GitHub issue URL>` | The same, with the issue read as intake and an execution report |
| `--pr-fix <PR URL>` and a fix request | A fix pushed to that PR's existing head, never a second PR |

## The workflow

```mermaid
flowchart LR
  A[Requirement / issue] --> S1[01 Preflight + Intake]
  S1 --> S2[02 Spec / Design]
  S2 --> S3[03 Implement + Review loop]
  S3 -->|review = pass| S4[04 Commit]
  S4 --> S5[05 Verification]
  S5 --> S6[06 Complete + PR]
  S3 -->|findings| S3
  S5 -->|mismatch, YOLO| S3
```

| Stage | What happens | Human gates (default mode) |
|-------|--------------|----------------------------|
| **01 Preflight + Intake** | Linked git worktree and feature branch; run events initialised; provider validated (missing framework is installed on confirmation); project context loaded from `docs/guidelines/architecture.md`; Jira/GitHub issue read | Provider install confirmation, only if missing |
| **02 Spec / Design** | Spec, plan and tasks written by the provider, then self-reviewed; spec and plan committed before code | Review interviews, then a start-implementation confirmation |
| **03 Implement + Review** | Implement, converge, run project checks, run `speckit-code-review` (spec-aware or lightweight, selected by spec scope), fix, repeat until `pass`. A circuit breaker bounds runaway loops | None. This is a **no-stop zone** in both modes |
| **04 Review + Commit** | Human reviews the result, then the implementation is committed (no push here; the implementation is pushed once in Stage 06) | Implementation approval |
| **05 Verification** | Optional. Updates and runs the project's `verify-<app>` skill, then judges the evidence against the acceptance criteria | Pass / investigate confirmation |
| **06 Complete + PR** | Tears down anything Stage 05 started, marks the spec `completed`, makes one final commit, pushes once, and opens a PR ready for review | `pr-publish` approval |

Details worth knowing:

- **The review gate is the only way out of Stage 03.** No pass, no commit.
- **Stage 05 is opt-in per repository**, set once at `--integration` time and independent of
  `--yolo`. When it is off, the report says it was skipped. An app that cannot start after one
  retry is reported `unavailable`: YOLO continues and marks the PR UNVERIFIED, default mode asks.
- **YOLO verification mismatches loop back** through Stage 03, up to 3 passes.
- **PRs are never duplicated.** An existing PR for the branch is reused. Submodules with local
  commits get their own PR where the remote is GitHub, and a failure there does not block the rest.
- **Commits are guarded.** They stage explicit paths and stop on credential-like files. Under
  `--yolo`, a diff touching CI or release config that the spec does not name stops before the push.

<img width="2120" height="3775" alt="spec-driven-development-Speckit-Auto-Skill drawio" src="https://github.com/user-attachments/assets/cbe59272-6c75-4f33-bdf9-ad7d0f6aaa22" />

## Quick start

**1. Install** the folder (see [Install and requirements](#install-and-requirements)).

**2. One-time repo setup** picks the provider and whether Stage 05 verification is enabled:

```bash
skill speckit-auto --integration github-speckit   # or: superpowers
```

This writes `.speckit/integration.json`, the only provider source. It also installs a missing
framework and writes the [coding rules](#coding-rules-in-agentsmd) block.

**3. Run a pipeline:**

```bash
# From a requirement, human review at the gates
skill speckit-auto "Add two-factor authentication to login form"

# From a GitHub issue (uses a connected GitHub MCP server) or a Jira issue (uses a connected Atlassian MCP server)
skill speckit-auto --issue https://github.com/OWNER/REPO/issues/42
skill speckit-auto --issue https://jira.example.com/browse/PROJ-123

# No human checkpoints
skill speckit-auto --yolo --issue https://jira.example.com/browse/PROJ-456

# Fix an existing open PR
skill speckit-auto --pr-fix https://github.com/owner/repo/pull/42 "Fix the failing test"
```

On Copilot and Claude Code invoke it as `/speckit-auto <flags>`. On OpenCode, copy
`assets/opencode/speckit-auto.md` to `~/.config/opencode/commands/speckit-auto.md` (or
`.opencode/commands/`) to get `/speckit-auto ...`; otherwise put the flags in the trigger
message. On Hermes Agent put the flags in the trigger message, for example `@hermes start DEMO-42 --issue <url>`.
On Antigravity, install the skill to `~/.gemini/config/skills/` (or `.agents/skills/`) and invoke
it as `/speckit-auto ...` (or pass the same flags in the prompt).

<img width="754" height="501" alt="image" src="https://github.com/user-attachments/assets/bc5e90df-0523-4951-a195-3b740d1d38c6" />

## Invocation reference

| Input | Meaning |
|-------|---------|
| free text | Requirement pipeline |
| `--issue <url>` | Issue pipeline. Jira browse URL or `https://<host>/<owner>/<repo>/issues/<n>` |
| `--pr-fix <PR URL>` + fix request | Fix an existing open GitHub PR. Cannot combine with `--issue` or `--integration` |
| `--integration <provider>` | Setup only, no pipeline. Providers: `github-speckit`, `superpowers` |
| `--coding-rules <true\|false>` | With `--integration` only: re-enable or opt out of the `AGENTS.md` rules |
| `--yolo` | Skips human checkpoints and authorizes opening a PR ready for review |
| `--run-id <uuid>` | Caller-supplied attempt ID, kept across resumes. A fresh retry needs a new one |
| `--worktree <path> --branch <name>` | Caller-chosen worktree and branch. Always a pair |

### Caller-chosen worktree

The path must sit directly under `<repo-root>/.worktrees/` (a relative path resolves against the
primary checkout). If that worktree exists with that branch the run reuses it; if neither exists
it creates them; anything in between stops the run. A supplied branch or worktree is never renamed
or moved. For `--pr-fix` a new worktree starts at the verified PR head. Without the flags the run
picks its own. On reuse, config merges by key: the primary checkout wins conflicts and
worktree-only keys are kept.

### Fixing an existing PR

`--pr-fix` needs an open GitHub PR, a fix request, `gh` access and push permission to the PR's
actual head repository. It reuses a matching spec when one exists, otherwise it uses
`speckit-code-review` in lightweight mode. It pushes only to the resolved PR head, never
force-pushes and never opens a second PR.
Default mode asks before updating the PR; `--yolo` authorizes it. Unrelated edits in a supplied
worktree are preserved and excluded. An inaccessible head, or edits that cannot be separated
safely, stop the run.

### Issue intake

- **Jira** is read only through a connected Atlassian MCP server. No `.env` credentials are read.
- **GitHub** is read with `gh`. A `/pull/<n>` URL stops with a pointer to `--pr-fix`.
- The PR body never copies the ticket description or comments. The full snapshot is `ticket.md`
  in the branch.

## Default vs YOLO mode

| | Default | YOLO (`--yolo`) |
|---|---------|------------------|
| Stage 02 | Review interviews and start-implementation confirmation | Autonomous self-review |
| Stage 03 | No-stop review loop | No-stop review loop |
| Stage 04 | Human approves the commit | Auto-commit with generated message |
| Stage 05 | Human confirms the verification result | Result auto-assessed against the spec |
| Stage 06 | `pr-publish` gate; declining skips the PR | Opens the PR ready for review |
| Best for | Production, regulated or high-stakes work | Internal tools, experiments, continuous delivery |

The implementation approval does not authorize publishing. Opening a PR is its own gate.
YOLO still runs the full review loop and, if enabled, verification. It only skips asking a human.

## Providers

The pipeline is a **provider factory**. Both providers run the same six stages. They differ in
which agents or skills execute each stage, the install layout and how fixes are applied
(adapters in `references/providers/`). The provider is read once from
`.speckit/integration.json` and fixed for the run. It is never inferred from repo contents, and
there is no global fallback or first-run prompt.

| Provider | Runs the stages with | Fits |
|----------|----------------------|------|
| `github-speckit` | Repo-installed GitHub Spec Kit agents (`/speckit.specify`, `/speckit.plan`, `/speckit.implement`, ...) | Spec Kit environments, CI |
| `superpowers` | The `obra/superpowers` skills (`brainstorming`, `writing-plans`, `subagent-driven-development`, ...) | Local and Claude Code workflows |

Installs are **pinned to verified commits** in
[references/providers/pins.md](references/providers/pins.md). Bumping them is a reviewed change,
never a run-time lookup.

Other `.speckit/integration.json` keys:

| Key | Default | Effect |
|-----|---------|--------|
| `verification` | absent = off | Enables Stage 05 |
| `verification_yolo` | `false` | Lets `--yolo` run Stage 05 by launching the app unattended |
| `commit_ticket` | `true` | `false` keeps the Jira snapshot `ticket.md` out of commits |
| `coding_rules` | `true` | `false` opts out of the `AGENTS.md` block |

## Features

### Coding rules in `AGENTS.md`

Agents tend to hand-write date math, parsers and retry loops that a project library already
provides. Setup writes a managed block from [assets/coding-rules.md](assets/coding-rules.md) into
the project's root `AGENTS.md`: reuse first, never hand-write what a maintained library does, no
new dependency without approval, keep changes small.

- `scripts/agents-rules.mjs` creates, appends or refreshes the block between
  `speckit-auto:coding-rules` markers and preserves every byte outside it. Re-running is safe.
- Claude Code loads `CLAUDE.md`, so setup also adds an `@AGENTS.md` import there.
- A `## Preferred libraries` table is drafted from declared non-dev dependencies (max 12 rows).
  It is yours to edit and is never overwritten. `agents-rules.mjs libraries validate` rejects
  unsafe names, undeclared packages and mismatched concerns.
- Setup commits it as `chore(agents): add speckit-auto coding rules`, unpushed. Merge it into the
  base branch, since pipeline worktrees are cut from there.
- Opt out with `"coding_rules": false`, or back in with `--integration <provider> --coding-rules true`.

Stage 01 validates the block with `agents-rules.mjs check`. Only a valid, supported block turns
the rules on. Then the plan must carry a `Reuse & dependencies` section (approving the plan
approves those dependencies), the implementer and reviewer receive the rules, and
`speckit-code-review` **v0.0.7+** fails the review on reinvented code or an undeclared
dependency. Without a valid block none of this runs.

### Project context

If `docs/guidelines/architecture.md` exists, Stage 01 parses it once into a context (repo map,
architecture pattern, dependency rule, linked guidelines) that every stage uses for task
placement, naming and architecture compliance. Guideline files load lazily and are cached. Without
it, the pipeline infers a repo map.

### Execution report

`--issue` runs keep `<artifact_folder>/execution-report.md` with stage progress and blockers. It
has no token or cost estimates.

### Progressive loading

`SKILL.md` is an entry point, not a manual. Only three files load at the start: the run contract,
the resolved provider adapter and the Stage 01 file. Everything else loads at the step that needs
it. The unselected provider and stages you are not in never load, and files already in context
are never re-read. Stage-local context is dropped on leaving a stage.

| File | Loads when |
|------|------------|
| `references/shared/operating-rules.md` | Pipeline entry |
| `references/providers/<provider>.md` | Pipeline entry, resolved provider only |
| `references/pipeline/stage-0N-*.md` | Entering that stage |
| `references/shared/run-events.md` | First event initialization, after the worktree gate |
| `references/shared/commit.md` | First commit gate |
| `references/shared/submodules.md` | A repo has `.gitmodules` or a workspace is a submodule |
| `references/shared/host-adaptation.md` | A step needs an ask tool, skill dir or install host key |
| `references/shared/integration-setup.md` | `--integration` runs |
| `references/providers/<provider>-install.md` | Provider validation failed |
| `references/pipeline/{jira,github}-intake.md` | `--issue` run with that tracker |
| `references/pr-fix/*` | `--pr-fix`, when the stage directs |

### Sub-skill dependencies

| Skill | Role |
|-------|------|
| `speckit-code-review` | Authoritative JSON pass/fail gate, spec-aware or lightweight by spec scope. Invoked as a skill so the verdict returns in-band |
| `create-verification-skill` | Generates the project's `verify-<app>` skill. Needed only if verification was enabled |

## Install and requirements

Copy the `speckit-auto` folder, plus `speckit-code-review` (and `create-verification-skill` if
you enable verification), into the host's skill directory:

| Host | Directory |
|------|-----------|
| GitHub Copilot | `~/.agents/skills/` or the repo's `.github/skills/` |
| Claude Code | `~/.claude/skills/` |
| OpenCode | `~/.config/opencode/skills/` |
| Hermes Agent | `~/.hermes/skills/` (`/opt/data/skills/` in Docker) |
| Antigravity | `~/.gemini/config/skills/` (global) or `.agents/skills/` (workspace) |

The skill is discovered automatically. OpenCode does not create a slash command for a skill; to run
`/speckit-auto ...` there, also install the bundled command template:

```bash
mkdir -p ~/.config/opencode/commands
cp speckit-auto/assets/opencode/speckit-auto.md ~/.config/opencode/commands/speckit-auto.md
```

Requirements:

- git, bash and **Node.js >=22.13** (checked before any worktree is created)
- Network access for `--issue`, and `gh` authenticated for GitHub issues and PRs
- Default mode needs the host's ask tool for the checkpoints (see
  [references/shared/host-adaptation.md](references/shared/host-adaptation.md))

## Structured run events

The pipeline writes append-only JSONL events to the worktree's `.speckit/events.jsonl`, with
atomic discovery at the source repo's `.speckit/runs/<run_id>.json`. Both are git-ignored. This
lets a monitor follow a run without parsing logs.

- Events cover stage boundaries, named approvals (`gate_waiting` / `gate_answered`), other input
  waits, confirmed PR URLs and terminal completion or failure.
- `--run-id` is optional. Resume keeps the ID and sequence; a fresh retry gets a new ID without
  truncating history.
- Emission uses Node builtins with JSON on stdin, never shell-interpolated JSON. A validation or
  write error stops the run explicitly. No raw answers, credentials or file contents are emitted.
- Completion is emitted only after the final commit and its single push succeed.

Schema, bounds and failure handling are in
[references/shared/run-events.md](references/shared/run-events.md). Manual host and provider
cases are in `test-case/speckit-auto/test-cases.md` in the source repository. The automated
helper tests do not prove live-host compliance.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| Pipeline stops asking for a provider | Run `--integration <provider>` once to write `.speckit/integration.json` |
| GitHub intake fails | `gh auth status` must succeed and the URL must be `https://<host>/<owner>/<repo>/issues/<n>` |
| Jira intake fails | Connect and authorize the Atlassian MCP server for the site |
| Stage 03 review loop does not converge | Tighten the acceptance criteria. Avoid vague words like "elegant" or "performant" |
| Missing framework | Install recovery runs on failed validation. If it still fails, restart the host and re-run |
| Event initialization or write error | Fix the reported cause and validate history before resuming. Never delete or truncate events |
| Missing or old Node | Install Node.js >=22.13 |
| `[Preflight] coding rules: none` | The `AGENTS.md` block is not on the base branch. Run `--integration` and merge its `chore(agents)` commit |
| `[Preflight] coding rules: skipped (<status>)` | The block is legacy, malformed, unsupported or newer. Restore one valid `v1` block via setup, or delete its markers |
| `update speckit-code-review to v0.0.7+ to use coding rules` | Upgrade the reviewer before running with rules enabled |
| Review loops on an `ARCH-*` "declare dependency" finding | The code added a library the plan never listed. The loop regenerates the plan to declare it, or removes it |

## Notes

Run state in `.superpowers/` is git-ignored. The Jira ticket snapshot
(`<artifact_folder>/ticket.md`) is committed with the artifacts unless `commit_ticket` is `false`.
