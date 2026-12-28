# factory-loop: Operating Loop for GitHub and Jira

## Overview

**factory-loop** runs the software-factory operator loop for any GitHub repository and Jira
project. It is not tied to a fixed repository, agent fleet, or tech stack: setup asks for the
GitHub repo, Jira project, and agent conventions, verifies GitHub CLI and Jira MCP access, reads
the target repository's own guidance, then runs the loop against that configuration.

The loop covers readiness blocks, PR triage and takeover, stuck tickets, post-merge Jira checks,
and ticket assignment under an open-PR limit. It never merges a PR and never stores credentials.

## When to Use

Use when the user says "factory loop", "run the factory", "operate the agents", or invokes
`/factory-loop`. Typical fits:

- A team tracks work in Jira and reviews changes in GitHub PRs.
- An agent fleet polls Jira labels/statuses and needs an operator to triage PRs.
- A repo has stale In Progress tickets or unaddressed reviews that need a recurring pass.

The target project needs a connected Jira MCP server and authenticated `gh` CLI. An agent fleet
is optional; without one, the skill still does readiness, triage, and reporting, and skips
inventing agent mentions.

## How It Works

1. **Setup.** Resolve the repo, Jira project, optional agents/labels, statuses, PR limit, and
   interval. Check `gh auth status` and `gh repo view`; if unauthenticated, ask the user to run
   `gh auth login` or export `GH_TOKEN`/`GITHUB_TOKEN` (never echoed or written to disk). Discover
   and verify Jira MCP tools by reading the project; if unavailable, ask the user to connect and
   authenticate the MCP server. Detect the target repo's stack from its `AGENTS.md`,
   `CONTRIBUTING`, README, manifests, and CI files.
2. **First-run confirmation.** Restate the resolved inputs and the passes, then wait for the
   user's go. Later loop passes need no new confirmation.
3. **Passes, in order:**
   - **Readiness blocks** — answer questions on tickets carrying the readiness label, then remove
     it; leave it when a product decision is needed or the label looks stale.
   - **PR triage** — run `scripts/triage-prs.sh <owner/repo>`, which prints one JSON line per open
     PR with head SHA, latest review verdict, follow comment, and last `@agent fix` mention. Report
     ready PRs, wait on followed PRs, review unreviewed PRs after 1h with the
     `<!-- factory-loop-review sha=<sha7> -->` marker, and take over fixes after 2.5h.
   - **Stuck tickets** — list In Progress tickets with no update for 12h (configurable) without
     changing their status.
   - **After a merge** — check merged PRs linked to Jira tickets against acceptance criteria and
     move fully covered tickets to Done.
   - **Assign tickets** — last, and only while open PRs are within the limit; applies configured
     labels/assignee and moves the next To Do ticket to In Progress.

## Features

- Works with any GitHub repository, Jira project, and tech stack.
- Configurable workflow statuses, readiness label, review markers, and agent labels.
- Runtime-neutral: uses the host's shell and Jira MCP tools.
- Safe by default: no merges, no credential persistence, confirmation before the first pass, and
  at most five PR reviews per pass unless the user approves more.
- Optional helpers: `speckit-code-review` for spec-aware reviews and `speckit-auto --pr-fix` for
  PR takeover when installed; otherwise it performs a direct diff review or worktree fix.

## Installation

- GitHub Copilot: `.github/skills/` or `~/.agents/skills/`
- Claude Code: `~/.claude/skills/`
- OpenCode: `~/.config/opencode/skills/` or `.opencode/skills/`
- Antigravity: `~/.gemini/config/skills/` (global) or `.agents/skills/` / `.agent/skills/`
  (workspace)

For an OpenCode `/factory-loop` command, copy `assets/opencode/factory-loop.md` to
`~/.config/opencode/commands/` (or `.opencode/commands/`) and restart the session.

## Compatibility

Runs on GitHub Copilot, Claude Code, OpenCode, Hermes Agent, and Antigravity. Requires `bash`,
`jq`, the `gh` CLI, Git, and a connected Jira MCP server. GitHub access uses `gh auth login` or a
`GH_TOKEN`/`GITHUB_TOKEN` environment variable.

## Configuration

Arguments override the setup questions:

| Input | Default |
| --- | --- |
| `repo` | required, `owner/name` |
| `jira_project` | required, project key |
| `agents` | optional comma-separated handles |
| `assign_labels` | optional, e.g. `yolo,{agent}` |
| `review_markers` | AgentOps markers + `factory-loop-review` |
| `readiness_label` | `agent-needs-info` (`none` disables) |
| `todo_status` / `in_progress_status` / `done_status` | `To Do` / `In Progress` / `Done` |
| `max_open_prs` | `5` |
| `interval` | `20m` |
| `stale_hours` | `12` |

## Examples

```text
/factory-loop repo=acme/app jira_project=APP interval=20m
```

```text
Run the factory loop for octo-org/billing with Jira project BILL. Use agents `agent-1,agent-2`,
assign labels `yolo,{agent}`, and check every 15 minutes.
```

If the runtime has no loop or schedule feature, the skill runs one pass and says so. Run the
triage parser self-test with `bash scripts/test-triage-prs.sh`.

## Troubleshooting

- **`gh` fails with 401/403** — run `gh auth login`, or export a valid `GH_TOKEN`/`GITHUB_TOKEN`
  in the shell that launched the agent, then verify with `gh repo view <repo>`.
- **Jira MCP tools missing or unauthorized** — connect and authenticate the Jira MCP server in
  the runtime, then retry; do not use `.env` credentials.
- **Triage output is empty** — confirm the repo argument is `owner/name`, `gh` can read it, and
  `jq` is installed.
- **No agents configured** — expected: assignment and agent mention steps are skipped until
  `agents` is supplied.

This skill is self-contained; `speckit-auto` and `speckit-code-review` are optional helpers, not
required dependencies.
