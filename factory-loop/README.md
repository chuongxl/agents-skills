# factory-loop: Operating Loop for GitHub and Jira

## Overview

**factory-loop** runs the software-factory operator loop for any GitHub repository and Jira
project. Setup asks for the repo, Jira project, and list of `agentops-client` names, verifies
GitHub CLI and Jira MCP access, and detects the target repo's stack from its own docs and CI.

With `agentops-client` names it assigns work to those agents. Without names it runs in self
mode: it skips agent assignment and implements tickets and fixes PRs itself. It never merges a
PR or stores credentials. A local JSON state file, locks/leases, idempotency keys, deduped
notifications, and an audit log make passes safe to rerun, restart, and run concurrently; see
[ROADMAP.md](ROADMAP.md) for the phased path toward opt-in merge, deploy, and monitoring.

## When to Use

Use when the user says "factory loop", "run the factory", "operate the agents", or invokes
`/factory-loop`. Typical fits:

- A team tracks work in Jira and reviews changes in GitHub PRs.
- An agent fleet polls Jira labels/statuses and needs an operator to triage PRs.
- A repo has stale In Progress tickets or unaddressed reviews that need a recurring pass.

Needs a connected Jira MCP server and authenticated `gh` CLI; the agent fleet is optional.

## How It Works

1. **Setup.** Resolve the repo, Jira project, `agentops-client` names, optional labels, statuses,
   PR limit, fix/timeout limits, dry-run, and interval. Check `gh auth status` and `gh repo view`;
   if unauthenticated, ask the user to run `gh auth login` or export `GH_TOKEN`/`GITHUB_TOKEN`
   (never echoed or written to disk). Discover and verify Jira MCP tools by reading the project;
   if unavailable, ask the user to connect and authenticate the MCP server. Detect the target
   repo's stack from its `AGENTS.md`, `CONTRIBUTING`, README, manifests, and CI files. Initialize
   gitignored `.factory-loop/` state with `scripts/factory-state.sh init`. If no agent names were
   provided, switch to self mode.
2. **First-run confirmation.** Restate the resolved inputs and the passes, then wait for the
   user's go. Later loop passes need no new confirmation.
3. **Passes, in order:**
   - **Readiness blocks** — use `how` to understand the referenced subsystem, answer questions
     on tickets carrying the readiness label, then remove it; leave it when a product decision is
     needed or the label looks stale.
   - **PR triage** — run `scripts/triage-prs.sh <owner/repo>`, which prints one JSON line per open
     PR with head SHA/time, base/stacked/mergeable/draft state, checks summary, labels, review
     decision/latest reviews/requested reviewers, latest review verdict (with stale flag), follow
     comment, and last `@agent fix` mention. Report ready PRs, flag conflicting or stacked-base
     PRs as blocked, wait on followed or pending reviews, route `CHANGES` to a named agent when
     configured, otherwise fix them directly in self mode using `speckit-auto --pr-fix`, review
     unreviewed PRs after 1h with `speckit-code-review` and the
     `<!-- factory-loop-review sha=<sha7> -->` marker, and take over stuck fixes after
     `agent_timeout_hours` (default 2.5h) in agent mode. Locks and idempotency keys prevent
     duplicate comments, mentions, and concurrent fixes; fix attempts are bounded by
     `max_fix_attempts`.
   - **Stuck tickets** — list In Progress tickets with no update for 12h (configurable) without
     changing their status, with one deduped notification per ticket update.
   - **After a merge** — process merges after the saved `mergedSince` cursor, check PRs linked to
     Jira tickets against acceptance criteria, move fully covered tickets to Done, and advance the
     cursor.
   - **Implement or assign tickets** — last, and only while open PRs are within the limit. In
     agent mode it applies configured labels/assignee and moves the next To Do ticket to In
     Progress; in self mode it implements the ticket with `speckit-auto`, verifies it using the
     verification skill from `create-verification-skill`, and opens a PR. Ticket locks prevent two
     runners from working the same ticket.

## Features

- Works with any GitHub repository, Jira project, and tech stack.
- Agent mode or self mode; configurable statuses, readiness label, review markers, and labels.
- Runtime-neutral: uses the host's shell and Jira MCP tools.
- Safe by default: no merges, no credential persistence, confirmation before the first pass, and
  at most five PR reviews per pass unless the user approves more.
- Persistent gitignored state with atomic writes, per-PR/ticket locks and TTL leases, idempotency
  keys, an append-only audit log, deduped notifications, a post-merge cursor, and dry-run mode.
- Bounded review/fix convergence (`max_fix_attempts`) and agent timeout takeover
  (`agent_timeout_hours`).
- Built on `speckit-auto`, `speckit-code-review`, `how`, and `create-verification-skill`;
  optional integration with ticketpilot.dev for the hosted agent fleet.

## Installation

- GitHub Copilot: `.github/skills/` or `~/.agents/skills/`
- Claude Code: `~/.claude/skills/`
- OpenCode: `~/.config/opencode/skills/` or `.opencode/skills/`
- Antigravity: `~/.gemini/config/skills/` (global) or `.agents/skills/` / `.agent/skills/`
  (workspace)

For an OpenCode `/factory-loop` command, copy `assets/opencode/factory-loop.md` to
`~/.config/opencode/commands/` (or `.opencode/commands/`) and restart the session.

## Dependencies

Install `factory-loop` together with these required companion skills:

| Skill | Used for |
| --- | --- |
| `speckit-auto` | Ticket implementation and `--pr-fix` takeovers |
| `speckit-code-review` | Reviewing unreviewed PRs and spec-aware verdicts |
| `how` | Understanding architecture and runtime flow before answering, reviewing, or changing code |
| `create-verification-skill` | Project-local verification skill for checking a change before pushing |

`ticketpilot.dev` is optional and provides the hosted `agentops-client` agent fleet. With names
from it, agent mode routes assignments and PR fixes there; otherwise self mode runs locally.

## Compatibility

Runs on GitHub Copilot, Claude Code, OpenCode, Hermes Agent, and Antigravity. Needs `bash`, `jq`,
`git`, `gh`, and a connected Jira MCP server (see Dependencies), with GitHub access via
`gh auth login` or `GH_TOKEN`/`GITHUB_TOKEN`.

## Configuration

Arguments override the setup questions:

| Input | Default |
| --- | --- |
| `repo` | required, `owner/name` |
| `jira_project` | required, project key |
| `agents` | optional comma-separated `agentops-client` names; empty = self mode |
| `assign_labels` | optional, e.g. `yolo,{agent}` |
| `assignee` | optional Jira account id or email set on assignment in agent mode |
| `review_markers` | AgentOps markers + `factory-loop-review` |
| `readiness_label` | `agent-needs-info` (`none` disables) |
| `todo_status` / `in_progress_status` / `done_status` | `To Do` / `In Progress` / `Done` |
| `max_open_prs` | `5` |
| `max_fix_attempts` | `3` per PR head |
| `agent_timeout_hours` | `2.5` |
| `dry_run` | `false` (`FACTORY_DRY_RUN=1` also honored) |
| `state_dir` | `.factory-loop` (`FACTORY_STATE_DIR` overrides) |
| `interval` | `20m` |
| `stale_hours` | `12` |

## Examples

```text
/factory-loop repo=acme/app jira_project=APP interval=20m
```

```text
Run the factory loop for octo-org/billing with Jira project BILL. Use agentops-client agents
`agent-1,agent-2`, assign labels `yolo,{agent}`, and check every 15 minutes.
```

Without a runtime loop/schedule feature, the skill runs one pass and says so.

### Scripts

- `scripts/factory-state.sh` — `init`, `show`, `get`, `update`, `cursor get|set`,
  `once`/`forget`, `lock`/`unlock`, and `audit` over `.factory-loop/state.json` and `audit.log`.
- `scripts/triage-prs.sh` — one deterministic JSON snapshot per open PR.
- `scripts/notify.sh` — deduped notifications; set `FACTORY_NOTIFY_CMD` (message on stdin) to
  route them to Slack, email, or another hook.

Run the script self-tests with:

```bash
bash scripts/test-triage-prs.sh
bash scripts/test-factory-state.sh
bash scripts/test-notify.sh
```

## Troubleshooting

- **`gh` fails with 401/403** — run `gh auth login`, or export a valid `GH_TOKEN`/`GITHUB_TOKEN`
  in the shell that launched the agent, then verify with `gh repo view <repo>`.
- **Jira MCP tools missing or unauthorized** — connect and authenticate the Jira MCP server in
  the runtime, then retry; do not use `.env` credentials.
- **Triage output is empty** — confirm the repo argument is `owner/name`, `gh` can read it, and
  `jq` is installed.
- **No agents configured** — expected self mode: agent assignment/mentions are skipped and the
  skill implements tickets and fixes PRs itself.
