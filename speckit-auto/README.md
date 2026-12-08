# Speckit Auto — Spec-Driven Delivery Pipeline

![Version](https://img.shields.io/badge/version-0.13.0-blue)

**Version**: 0.13.0
**Author**: Alex Nguyen

## Overview

Speckit Auto runs a complete spec-driven delivery pipeline from a requirement, Jira issue or GitHub issue:
intake, spec/design, implementation, an automatic `speckit-code-review` remediation loop until
pass, then human review (default mode) or fully automated (YOLO mode) commit and push, optional verification, and a gated draft PR.

It is a **provider factory**: the same pipeline runs on either of two pluggable providers,
selected once and fixed for the run:

| Provider | What runs the stages |
|----------|----------------------|
| `github-speckit` | Repo-installed GitHub Spec Kit agents (`/speckit.specify`, `/speckit.plan`, `/speckit.implement`, ...) |
| `superpowers` | The `obra/superpowers` skills library (`brainstorming`, `writing-plans`, `subagent-driven-development`, ...) |

Both providers run the same six shared pipeline stages; only the stage agents/skills, install
layout, and fix-application style differ (provider adapters under `references/providers/`).

The pipeline:

1. **Stage 01 — Preflight + Intake**: linked worktree + feature branch, mandatory startup
   framework recovery gate (checks provider skills/agents and auto-installs on user confirmation
   if missing), project context from
   `docs/guidelines/architecture.md`, issue intake when `--issue` is used.
2. **Stage 02 — Spec / Design**: spec, plan, tasks via the provider's stages, with review
   interviews (default mode) or autonomous self-review (YOLO), a mandatory self-review gate, and a
   spec/plan commit before implementation starts.
3. **Stage 03 — Implement + Code Review Loop** (NO-STOP ZONE): implement → converge/verify → run
   `speckit-code-review` → fix → repeat until `pass`. No human gates in either mode.
4. **Stage 04 — Human Review / Implementation Commit**: default mode asks for human approval
   before committing; YOLO mode auto-commits. Both modes push the implementation and hand off to
   Stage 05.
5. **Stage 05 — Verification** (conditional): only runs when verification was enabled at
   `--integration` setup time. Updates the project's generated `verify-<app>` skill for the
   just-implemented feature, runs it, and assesses the captured evidence against the spec's acceptance criteria, then asks
   for a pass/investigate confirmation (default mode). In YOLO the assessment is the gate: a
   mismatch loops back through Stage 03 (max 3 passes), a clean result continues. An app that cannot run after one retry is reported as `unavailable`: YOLO continues and the PR is marked UNVERIFIED, default mode asks whether to continue. Skipped entirely (with a
   report line saying so) when verification was not opted into.
6. **Stage 06 — Clean / Commit / Push / PR / Complete**: tears down anything Stage 05 launched,
   commits verification artifacts (if any), marks the spec `completed` and pushes it. Opening a
   pull request sits behind its own gate: default mode asks (`pr-publish`) and skips the PR when
   declined; YOLO opens the draft PR on its own. An existing PR for the branch is reused, never
   duplicated; submodules with local commits get their own PR where the remote is GitHub —
   non-blocking per repo.

## Install

Copy the `speckit-auto` folder (with `speckit-code-review`) into the host's
skill directory: `~/.agents/skills/` (Copilot), `~/.claude/skills/` (Claude Code),
`~/.config/opencode/skills/` (OpenCode), or `~/.hermes/skills/` (Hermes Agent; `/opt/data/skills/`
inside its Docker container). The skill is auto-discovered from those locations.
Requires git, bash, and Node.js >=22.13 for the built-in structured event producer. Also copy
`create-verification-skill` if this repo opts into Stage 05 verification — it's a conditional
dependency, only invoked when verification was enabled at `--integration` setup time.

**Key rule**: Stage 03 is a **NO-STOP ZONE** in both default and YOLO modes; code review loops continue automatically until the spec is satisfied.

<img width="754" height="501" alt="image" src="https://github.com/user-attachments/assets/bc5e90df-0523-4951-a195-3b740d1d38c6" />

<img width="2120" height="3775" alt="spec-driven-development-Speckit-Auto-Skill drawio" src="https://github.com/user-attachments/assets/cbe59272-6c75-4f33-bdf9-ad7d0f6aaa22" />

### Provider System

Speckit Auto resolves its provider only from repo-local `.speckit/integration.json`.
Missing or invalid config stops the pipeline and directs you to `--integration <provider>`.
There is no global fallback or first-run provider prompt. The same file's `verification` field
(also set at `--integration` setup time) gates Stage 05.

Supported providers:

| Provider | Location | Use Case |
|----------|----------|----------|
| `github-speckit` | Repo-installed GitHub Spec Kit agents | GitHub Actions + Spec Kit environment |
| `superpowers` | Superpowers skills library (obra/superpowers) | Local, Claude Code, flexible environments |

Each provider includes stage-specific reference files that implement the pipeline logic for that environment.

### YOLO vs Default Mode

**Default Mode** (recommended for critical features):
- Runs Stages 01–06 with Stage 02 approvals, implementation-start confirmation, Stage 04 review,
  and (when verification is enabled) the Stage 05 verification confirmation
- Requires explicit human approval before implementation commit/push
- Requires explicit human approval before a pull request is opened — the implementation approval
  alone does not authorize publishing the branch
- Best for production, regulatory, or high-stakes work

**YOLO Mode** (`--yolo` flag):
- Runs the same six stages, skipping human approvals and using autonomous checks
- Stage 04 auto-commits; Stage 06 marks the spec completed and pushes the completion commit
- Opens the draft pull request without a human wait — `--yolo` is the authorization to publish
- Ideal for internal tools, experiments, or when continuous delivery is the goal
- All code still passes speckit-code-review before merge; if verification is enabled, it still
  runs — YOLO only skips asking a human to confirm the result

**Verification is independent of mode.** It is enabled or disabled once, per repo, at
`--integration` setup time — not per run, and not tied to `--yolo`.

---

## 3. Quick Start

### Installation

#### GitHub Copilot CLI
Speckit Auto is auto-discovered from `~/.agents/skills/` or the repository's `.github/skills/` path, depending on how the skill is installed. No manual setup is required after copying the skill into one of those locations.

#### Claude Code
Install the skill from the Superpowers skills library, or copy the skill directory to `~/.claude/skills/`.

#### Local Usage (Standalone)
Clone the skill.

### First Use: Default Mode (With Human Review)

```bash
# Requirement pipeline (default mode, human review at the end)
skill speckit-auto "Add two-factor authentication to login form"

# Jira pipeline (requires a connected Atlassian MCP server)
skill speckit-auto --issue https://jira.example.com/browse/PROJ-123

# GitHub issue pipeline (uses `gh`, no .env keys)
skill speckit-auto --issue https://github.com/OWNER/REPO/issues/42

# Fully automated: no human checkpoints
skill speckit-auto --yolo --issue https://jira.example.com/browse/PROJ-456

# Optional caller-supplied attempt UUID, retained on resume
skill speckit-auto --run-id 123e4567-e89b-42d3-a456-426614174000 --issue https://jira.example.com/browse/PROJ-123

# Caller-chosen worktree and branch (reused if present, created if not)
skill speckit-auto --run-id 123e4567-e89b-42d3-a456-426614174000 --worktree .worktrees/proj-123-run1 --branch agentops/proj-123-run1 --issue https://jira.example.com/browse/PROJ-123

# Fix an existing open PR without creating another one
skill speckit-auto --pr-fix https://github.com/owner/repo/pull/42 "Fix the failing test"
```

On Copilot/Claude Code invoke as `/speckit-auto <flags>`; on OpenCode and Hermes Agent embed the
flags in the trigger message (e.g. a Slack thread `@hermes start DEMO-42 --issue <url>`).

### Caller-chosen worktree

`--worktree <path> --branch <name>` (always together) names the worktree and branch the run uses.
The path must sit directly under `<repo-root>/.worktrees/`; a relative path resolves against the
primary checkout. If that worktree exists with that branch, the run reuses it; if neither exists,
the run creates it. Anything in between stops the run. For `--issue` and requirement runs the
skill still chooses and syncs the base branch, but it never renames or moves a supplied branch or
worktree. For `--pr-fix` a new worktree starts at the verified PR head. Without the flags the
run picks its own worktree as before. On reuse, config is merged by key: the primary checkout wins
conflicts, and worktree-only keys are retained.

### Fix an existing PR

`--pr-fix <PR URL>` requires an open GitHub PR and a fix request. It reuses a validated supplied
worktree or creates one from the PR head, reuses a relevant spec when available, and reviews the
PR directly when none exists. Default mode asks before updating the PR; `--yolo` authorizes the
update. The pipeline pushes only to the resolved PR head, never force-pushes, and never opens a
second PR. Unrelated edits in a supplied worktree are preserved and excluded from the fix; an
inaccessible head or edits that cannot be separated safely stop the run.

### Provider setup (one-time)

```bash
skill speckit-auto --integration github-speckit   # or superpowers
```

Writes `.speckit/integration.json` in the repo — the **only** provider source (no global state).
Without it, the pipeline stops and asks you to run the command above. Missing framework
installations (Spec Kit agents not in the repo, superpowers skills not installed) are also
repaired by this setup command, per provider.

Provider installs are **pinned to verified commits** in
[references/providers/pins.md](references/providers/pins.md) (spec-kit v1.4.0, superpowers v7.0.2 as of
2026-11-16); bumping them is a reviewed change, never a run-time lookup. Other keys in
`.speckit/integration.json`: `verification_yolo` (default `false`: `--yolo` skips Stage 05 unless you allow the
app to be launched unattended) and `commit_ticket` (default `true`: set `false` to keep the Jira snapshot
`ticket.md` out of commits). Commits stage explicit paths and stop on credential-like files; under `--yolo`
a diff touching CI/release config the spec does not name stops the run before the push.

### Jira MCP in the project

Jira `--issue` runs need an Atlassian MCP server. Setup asks whether the project reads Jira and, if no
server is configured, offers to add one to `.mcp.json` (Claude Code, Copilot) or `opencode.json`
(OpenCode); Hermes Agent is configured in its own settings. The file holds no credentials and is left
uncommitted. Commit it to the base branch, restart and approve the server.

A browser sign-in may be shared by projects that use the same endpoint. A project that needs its own
Atlassian account uses an API token instead: the project file references it and you store it yourself, in
`.claude/settings.local.json` (Claude Code), an environment variable (Copilot) or
`~/.config/atlassian-mcp/<repo>` (OpenCode). Your organization admin must allow API-token authentication.

### Coding rules in `AGENTS.md`

AI agents tend to hand-write generic code (date math, parsers, retry loops, validation) that a
library already in the project provides. Setup therefore also writes a managed block into the
project's root `AGENTS.md`, which coding agents load in every session:

- **What it writes:** the rules in [assets/coding-rules.md](assets/coding-rules.md) — reuse first,
  never hand-write what a maintained library does, no new dependency without approval, keep changes
  small — between `speckit-auto:coding-rules` markers.
- **How:** `scripts/agents-rules.mjs` creates `AGENTS.md` when it is missing, appends the block
  when the file has none, refreshes the block when it is older or was edited, and otherwise does
  nothing. It splices only the marker-to-marker slice: line endings, trailing whitespace and all
  other bytes outside the block are preserved. Re-running setup is safe.
- **Claude Code:** it loads `CLAUDE.md`, so on that host setup also makes `CLAUDE.md` import the
  file with an `@AGENTS.md` line.
- **Your part:** setup drafts a `## Preferred libraries` table (concern → library) deterministically
  from **declared, non-dev** dependencies through a fixed catalog of unambiguous concerns, capped
  at 12 rows. It is yours to edit and is never overwritten; `agents-rules.mjs libraries validate`
  accepts other declared packages under supported concerns and recognizes earlier concern labels
  without rewriting the table. It rejects unsafe names, undeclared packages, unsupported concerns
  and known concern/library mismatches.
- **Commit:** `chore(agents): add speckit-auto coding rules`, separate from any feature work and
  not pushed. Merge it into the base branch — pipeline worktrees are cut from there.
- **Opt out / back in:** set `"coding_rules": false` in `.speckit/integration.json`, or re-enable
  with `/speckit-auto --integration <provider> --coding-rules true`.

Stage 01 validates the block with `agents-rules.mjs check`; only a valid, supported block is passed
downstream as `coding_rules`. With one, the plan must carry a `Reuse & dependencies` section
(approving the plan approves the new dependencies it lists), the implementer and reviewer receive
the cached object, and `speckit-code-review` **v0.0.7+** fails the review on reinvented code or an
undeclared dependency. Without a valid block, none of this runs.

## Project Context

If the repo has `docs/guidelines/architecture.md`, Stage 01 parses it once into an in-memory
project context (repo map, arch pattern, dependency rule, linked guideline files) that every
stage must use for task assignment, naming, and architecture compliance. Guideline files are
lazy-loaded and cached. If `docs/guidelines/` is absent, the pipeline continues with an inferred
repo map.

## Sub-Skill Dependencies

- `speckit-code-review` — authoritative JSON pass/fail gate; the only way Stage 03 exits
- `create-verification-skill` — generates/updates the project's `verify-<app>` skill; conditional
  on the `verification` opt-in persisted at `--integration` setup time; not needed if verification
  was never enabled for this repo

## Progressive Loading (context budget)

`SKILL.md` is an entry point, not a manual. Only three reference files are loaded at the start of
a pipeline run — the run contract, the resolved provider adapter, and the Stage 01 file. Every
other file loads at the exact moment its step runs:

| File | Load trigger |
|------|--------------|
| `references/shared/operating-rules.md` | pipeline entry (run contract) |
| `references/providers/<provider>.md` | pipeline entry — resolved provider only |
| `references/pipeline/stage-0N-*.md` | entering that stage |
| `references/shared/run-events.md` | after the worktree gate, at first event initialization |
| `references/shared/commit.md` | first commit gate (Stage 02 → 03) |
| `references/shared/host-adaptation.md` | a step needs an ask tool, skill dir, or install host key |
| `references/shared/integration-setup.md` | `--integration` runs (no stage file loads at all) |
| `references/providers/<provider>-install.md` | provider validation failed — never on a healthy run |
| `references/pipeline/jira-intake.md` | `--issue` run with a Jira URL |
| `references/pipeline/github-intake.md` | `--issue` run with a GitHub issue URL |

Rules enforced by the skill: never load the unselected provider, never load a stage you are not
in, never re-read a file already in context, and drop stage-local context (interviews, failed
review bodies, unused guideline files) when leaving a stage.

## Structured run events

Version 0.5.0 writes append-only contract-v1 JSONL to the actual worktree's
`.speckit/events.jsonl`. After the worktree gate, `scripts/run-events.mjs init` records the
run/stage start and atomic discovery at the source repo's `.speckit/runs/<run_id>.json`.
Discovery is refreshed when a provisional worktree moves. Both locations are git-ignored.

`--run-id <uuid>` is optional on every host. Without it, the pipeline generates a UUID once.
Resume retains the ID and sequence; a fresh retry gets a new ID without truncating history.
The helper path is resolved from the installed skill folder, never the project cwd.
Setup-only invocations do not initialize events.

Stages emit boundaries, default-mode named approvals, other input waits, confirmed PR URLs,
and terminal completion/failure. Request changes answers the gate and restarts work, not a
failed run. YOLO emits no waits for skipped gates. Completion follows required implementation
and spec completion pushes, not just a passing review. PR events require a real HTTPS URL.
The Stage 06 `pr-publish` decision is a named approval (`gate_waiting` / `gate_answered`),
not a free-form question; declining it skips the PR and the run still completes.

The standalone helper uses Node builtins and JSON stdin via an argument-vector invocation,
never interpolated shell JSON. An event validation/write error stops the pipeline explicitly
without a success claim. No raw answers, credentials, file contents, or tool output are emitted.
See [references/shared/run-events.md](references/shared/run-events.md) for the exact invocation,
schema, bounds, resume, and failure behavior.

For Agent Ops, deploy the monitor and migrations first, then client 0.5.0, then this skill
0.5.0. Old agents remain accepted by the monitor; new clients with old skills retain log
fallback until this producer is installed. This release does not automatically install a
package or replace an installed skill. Copy the reviewed bundle explicitly after deployment.

Manual host/provider approval cases are listed in `test-case/speckit-auto/test-cases.md` in
the source repository. The automated helper and instruction tests do not execute those cases
or prove compliance by a live host. Record manual results separately.

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| "Which provider?" on every run | Run `--integration <provider>` once to persist |
| GitHub intake fails | Ensure `gh auth status` succeeds, and the URL is `https://<host>/<owner>/<repo>/issues/<n>` |
| Jira intake fails | Ensure the Atlassian MCP server is connected and authorized for the site |
| Stage 03 review loop doesn't converge | Simplify the spec's acceptance criteria; avoid vague language ("elegant", "performant") |
| Missing framework | At startup and any later step, failed provider validation triggers install recovery; if still failing after install, stop and ask the user to restart Copilot / Claude Code / OpenCode / Hermes Agent, then re-run |
| Event initialization/write error | Repair the reported cause and validate existing history before resume; never delete/truncate events to continue |
| Missing/old Node | Install Node.js >=22.13 before a pipeline run; no third-party emitter packages are needed |
| `[Preflight] coding rules: none` | The `AGENTS.md` block is not on the base branch: run `--integration <provider>` and merge its `chore(agents)` commit |
| `[Preflight] coding rules: skipped (<status>)` | The block is legacy, malformed, unsupported or written by a newer skill; rules are not enforced. Restore one valid `v1` block via setup, or delete its markers |
| `update speckit-code-review to v0.0.7+ to use coding rules` | The installed reviewer predates the `coding_rules` input; upgrade it before running with rules enabled |
| Review loops on an `ARCH-*` "declare dependency" fix | The implementation added a library the plan never listed; the loop regenerates the plan to declare it, or removes it |

## Notes

- Run state (`.superpowers/`) is git-ignored; the relocated Jira ticket snapshot
  (`<artifact_folder>/ticket.md`) is committed with the artifacts.
- The Jira execution report (`<artifact_folder>/execution-report.md`, `--issue` runs only)
  tracks stage progress and blockers — no token or cost estimates.