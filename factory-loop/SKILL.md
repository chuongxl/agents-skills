---
name: factory-loop
description: Run the software-factory operator loop for any GitHub repository and Jira project. Watches Jira and GitHub PRs, answers readiness blocks, triages PRs and takes over missing reviews or stuck fixes, flags stuck In Progress tickets, checks tickets after merge, and implements or assigns the next ticket under the open-PR limit. Assigns work to `agentops-client` agents when the user supplies names, otherwise implements tickets and fixes PRs itself. Use when the user says "factory loop", "run the factory", "operate the agents", or invokes /factory-loop.
compatibility: "Runs on GitHub Copilot, Claude Code, OpenCode, Hermes Agent, and Antigravity. Requires bash, jq, the gh CLI, a connected Jira MCP server, and the companion skills speckit-auto, speckit-code-review, how, and create-verification-skill. Optional: ticketpilot.dev hosted agentops-client agent fleet. GitHub access uses gh auth login or GH_TOKEN/GITHUB_TOKEN."
license: MIT
allowed-tools: bash glob grep view create edit skill ask_user
metadata:
  author: Alex Nguyen
  version: "0.1.0"
---

# Factory Loop

Operate the software-factory loop for one GitHub repository and one Jira project. This skill is
runtime-neutral: use whatever Jira MCP tools and shell (`gh`, `git`, `jq`, `bash`) your runtime
has. Do not assume a repository, language, package manager, agent fleet, or Jira workflow until
setup resolves it.

Run the passes below in order, then repeat on a timer until the user stops you.

## Setup (once per loop session)

Arguments override any values the user gives in conversation.

| Input | Default |
| --- | --- |
| `repo` | required — GitHub `owner/name` |
| `jira_project` | required — Jira project key |
| `agents` | optional — comma-separated `agentops-client` names for mentions and assignment; empty = self mode |
| `assign_labels` | optional — labels added when assigning, e.g. `yolo,{agent}` (substitute `{agent}` per agent) |
| `review_markers` | optional regex for agent review comments; default matches AgentOps markers and `factory-loop-review` |
| `readiness_label` | `agent-needs-info`; set `none` to skip readiness blocks |
| `readiness_pattern` | `Agent readiness check: this ticket needs more information` |
| `todo_status` / `in_progress_status` / `done_status` | `To Do` / `In Progress` / `Done` |
| `max_open_prs` | 5 |
| `interval` | 20m |
| `stale_hours` | 12 |

Before the loop, do this access and context setup:

1. **GitHub repo and auth.** Run `gh auth status`. If it is not authenticated, ask the user to
   either run `gh auth login` themselves or export `GH_TOKEN` / `GITHUB_TOKEN` in the shell
   environment the agent inherits. Never ask the user to paste a token into chat, never echo it,
   and never persist it to disk. Verify access with
   `gh repo view <repo> --json nameWithOwner,defaultBranchRef` before continuing.
2. **Jira MCP auth.** Discover the Jira MCP tools available in the runtime and verify them by
   reading the project and one issue. If the server is missing or unauthorized, ask the user to
   connect and authenticate the Jira MCP server, then retry. Use MCP for every Jira read and
   write; do not read Jira credentials from `.env` or files.
3. **Target repo stack.** Read the target repo's own guidance (`AGENTS.md`, `CONTRIBUTING*`,
   `README*`, CI workflows, package manifests) from a local checkout or worktree, or via `gh` if
   none exists. Record its documented setup, check, test, and worktree commands. If they are
   missing and a fix or review will need them, ask the user. Never hardcode a stack command.
4. **Companion skills.** Confirm `speckit-auto`, `speckit-code-review`, `how`, and
   `create-verification-skill` are installed; if any is missing, tell the user to install it
   before continuing. `ticketpilot.dev` is an optional integration for the hosted agent fleet.
5. **Agent fleet.** Ask the user for the list of `agentops-client` names to assign work to. If
   they provide names, run in **agent mode**: assign tickets and `@agent fix` mentions go to
   those agents. If they provide none, run in **self mode**: skip agent assignment, and implement
   tickets and PR fixes yourself (see passes 1 and 2/3).
6. **First-run confirmation.** Before the first pass, restate the resolved inputs (including
   agent mode or self mode) and the five tasks, and wait for the user's go. Later loop passes
   need no new confirmation. Never merge a PR. Before any write (comment, label, transition,
   push), verify current state with `gh` and Jira reads; writes are visible to the team.

## Pass order

### 5. Readiness blocks

Skip when `readiness_label` is `none` or the label does not exist in the Jira project. A ticket
with the readiness label has a comment matching `readiness_pattern`, usually with numbered
questions.

1. Read the newest matching comment, the ticket, and the code and docs it points to.
2. Answer every question in a ticket comment. If an answer conflicts with the current
   description, ask the user before editing the description.
3. When all questions are answered, remove the label so the readiness checker re-runs.
4. If a question needs a product decision you cannot derive, leave the label and ask the user.
5. Stale label: if the readiness comments are weeks old and the ticket's PRs are already open or
   merged, do not remove the label. Ask the user.

### 2 and 3. PR triage

Run the bundled `scripts/triage-prs.sh <repo>` from the skill directory. Pass `review_markers` as
the second argument only when the user configured a custom regex. It prints one JSON line per
open PR: head SHA and last commit time, latest review verdict, follow comment, and last `@agent
fix` mention.

Ignore CI failures caused by billing or infrastructure (for example GitHub Actions billing or
Vercel preview limits), not code.

Per PR, using the latest agent review:

- **OK** (`No blocking issues`): tell the user it is ready to review and merge.
- **CHANGES**: if a follow comment says an agent is following this PR, wait. Otherwise, in agent
  mode comment `@<agent> fix the issues in the comment <review comment url>` from the owner
  account, choosing an agent with a free slot (max 2 active tickets each). In self mode there is
  no agent to mention or wait for — fix the PR yourself now (see **Fix stuck**).
- **FAILED** (for example `spawn claude ENOENT`): the agent environment is broken, not the PR.
  Report the error and agent to the user once and treat the PR as having no review.
- **No review** after 1h from the head commit, or **FAILED**: review it yourself the way an agent
  does. Use `speckit-code-review` (spec-aware when a spec exists; direct diff review otherwise).
  Post the result as a PR comment starting with
  `<!-- factory-loop-review sha=<head sha7> -->` (not the agents' marker, so their dedup is
  untouched) and use the same verdict wording: `No blocking issues` or `Changes requested`. A PR
  with merge conflicts or a stacked base other than the repo's default branch is blocked by that
  alone: say so in a short review and re-review after the rebase.
- **Fix stuck**: in self mode, immediately for a `CHANGES` review; in agent mode, after 2.5h
  with no new commit following a `CHANGES` review or an `@agent fix` mention. Use
  `speckit-auto --pr-fix` in a `.worktrees/` worktree (or the repo's documented worktree
  convention); if its pipeline does not fit the repo, fix directly in a worktree. Merge the
  latest default branch first and run the repo's documented checks before pushing.

Do not use more than 5 PR reviews per pass unless the user approves a bigger batch.

### 2b. Stuck tickets

Search Jira for `project = <jira_project> AND status = "<in_progress_status>" AND updated <=
-<stale_hours>h`. List them for the user to validate. Do not change their status. Mark which
ones have an open PR.

### 4. After a merge

For each newly merged PR that links a Jira ticket (ticket key in title, body, or branch), compare
the default branch with the ticket's acceptance criteria. If all are covered, move the ticket to
`done_status`. If not, handle the gaps (see pass 1) or report them to the user. No Jira link
means no Jira change.

### 1. Implement or assign tickets (last, and only under the limit)

Count open PRs first. If more than `max_open_prs`, do not start more work and say why.

Take the next ticket in `todo_status` by priority, read it, and skip unclear or already-delivered
ones.

- **Agent mode** (`agents` configured): apply the configured assignment convention
  (`assign_labels`, plus assignee if configured) and move the ticket to `in_progress_status`.
  Agents that poll `in_progress_status` pick it up from there.
- **Self mode** (no `agents`): do not add agent labels or mentions. Move the ticket to
  `in_progress_status`, implement it yourself with `speckit-auto` when its pipeline fits the
  repo (otherwise directly in a worktree following the repo's documented conventions), verify
  with the project verification skill from `create-verification-skill`, run the repo's checks,
  and open a PR linking the ticket. Use `how` when you need to understand unfamiliar code.

## Report format

End each pass with: open PR count, PRs ready to merge, PRs waiting on an agent, PRs you took
over or fixed, tickets moved or implemented, and questions for the user. Say what you did not
check.

## Rules learned

- A failed review comment is not a review. Check the verdict text, not just that a comment exists.
- Verify with `gh api` and Jira reads before acting. Writes are visible to the team.
- Never merge a PR, never echo or persist credentials, and never touch agent state outside the
  configured repository and Jira project.
