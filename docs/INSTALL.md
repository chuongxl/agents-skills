# Installation

How to install the skills in this repository into each supported agent.

## 1. Pick an install location

| Agent | Location | Scope |
|-------|----------|-------|
| GitHub Copilot CLI | `~/.agents/skills/` | user-wide, all repos |
| GitHub Copilot (repo) | `.github/skills/` | one repository |
| Claude Code | `~/.claude/skills/` | user-wide |
| Claude Code (repo) | `.claude/skills/` | one repository |
| OpenCode | `~/.config/opencode/skills/` | user-wide |
| OpenCode (repo) | `.opencode/skills/` | one repository |
| Antigravity (global) | `~/.gemini/config/skills/` | user-wide |
| Antigravity (workspace) | `.agents/skills/` (or `.agent/skills/`) | one repository |

## 2. Copy the skills you want

```bash
# One skill, user-wide
mkdir -p ~/.agents/skills
cp -r speckit-auto ~/.agents/skills/

# All skills, user-wide
for skill in */SKILL.md; do
  cp -r "$(dirname "$skill")" ~/.agents/skills/
done
```

Prefer symlinks while developing, so edits take effect without re-copying:

```bash
ln -sfn "$PWD/speckit-auto" ~/.agents/skills/speckit-auto
```

### OpenCode slash commands (optional)

OpenCode discovers skills, but it does not auto-create slash commands for them. This repo ships
command templates for each skill under `<skill>/assets/opencode/<skill>.md`. To install them
user-wide:

```bash
mkdir -p ~/.config/opencode/commands
for skill in */assets/opencode/*.md; do
  cp "$skill" ~/.config/opencode/commands/
done
```

Or install one command (example):

```bash
mkdir -p ~/.config/opencode/commands
cp speckit-auto/assets/opencode/speckit-auto.md ~/.config/opencode/commands/speckit-auto.md
```

For a repo-local command instead, copy to `.opencode/commands/<skill>.md`. OpenCode discovers
`.md` command files at session start, so restart the session after copying. Then start a skill
with `/speckit-auto`, `/speckit-code-review`, `/job-security-scan`, `/how`,
`/create-verification-skill`, or `/factory-loop`.

### Antigravity

Antigravity (the `agy` CLI / Antigravity IDE) discovers skills from
`~/.gemini/config/skills/<name>/SKILL.md` (global) and from workspace
`.agents/skills/` (also `.agent/`, `_agents/`, `_agent/`) while walking up to
the git root. Copy a skill folder to the location you want:

```bash
# user-wide
mkdir -p ~/.gemini/config/skills
cp -r speckit-auto ~/.gemini/config/skills/

# or workspace-local (shared with other .agents-compatible tools)
mkdir -p .agents/skills
cp -r speckit-auto .agents/skills/
```

Skills are picked up as slash commands (for example `/speckit-auto ...`).

## 3. Restart the agent session

Skills are discovered at session start. Restart your IDE or CLI session, then
confirm the skill resolves by naming it directly (for example, "run
speckit-code-review").

## Dependency Graph

Some skills call others. Install the dependencies too, or the caller will fail
mid-run.

| Skill | Requires |
|-------|----------|
| `speckit-auto` | `speckit-code-review`, `create-verification-skill` (conditional — only needed if Stage 05 verification is opted into) |
| `speckit-code-review` | — |
| `job-security-scan` | — |
| `factory-loop` | `speckit-auto`, `speckit-code-review`, `how`, `create-verification-skill` (optional: ticketpilot.dev agent fleet) |

For `speckit-auto` you effectively want the speckit-related skills installed
together — `speckit-code-review` and `speckit-auto` unconditionally,
plus `create-verification-skill` if you plan to opt into verification.

## Per-Skill Prerequisites

### `job-security-scan`

Needs `bash`, `git`, and Python 3.8+. Security tools are installed on first run
via Homebrew (macOS) or curl/apt (Linux):

```bash
bash ~/.agents/skills/job-security-scan/scripts/install-tools.sh
```

Then edit `assets/repository.md` to describe your team and repos before the
first scan.

### `speckit-auto`

Choose an integration provider once; the choice is persisted:

```
speckit-auto --integration github-speckit   # repo-installed GitHub Spec Kit agents
speckit-auto --integration superpowers      # the obra/superpowers skills library
```

Invocation differs per host: `/speckit-auto ...` on GitHub Copilot and Claude Code. On OpenCode,
install the bundled command templates (see step 2) to run `/speckit-auto ...` (and the other
skills the same way); otherwise put the same flags in a natural-language message and ask the agent
to use the `speckit-auto` skill. `speckit-auto` auto-detects the host at runtime via
`references/shared/host-adaptation.md`.

### `factory-loop`

Needs `bash`, `jq`, `git`, the `gh` CLI, a connected Jira MCP server, and the companion skills
`speckit-auto`, `speckit-code-review`, `how`, and `create-verification-skill`. Optional:
ticketpilot.dev for the hosted `agentops-client` agent fleet. Authenticate GitHub with
`gh auth login` or by exporting `GH_TOKEN`/`GITHUB_TOKEN` in the agent's shell; connect and
authenticate Jira through the runtime's MCP configuration. The skill asks for the target GitHub
repo, Jira project, and `agentops-client` names on setup, then detects the target repo's own
stack from its docs and CI files. If no agent names are given, it runs in self mode and
implements tickets and PR fixes directly.

## Keeping Installs Consistent

Whichever agent you use, the following must stay aligned:

- Folder name equals the `name` in `SKILL.md` frontmatter.
- Trigger phrases in `description` are identical across agents.
- `speckit-code-review` is invoked as a **skill**, never as a background task
  agent — its caller needs the JSON verdict in-band.

Run the validator before installing to confirm the definitions are well formed:

```bash
python3 tools/validate_skills.py
```

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Agent does not see the skill | Session started before the copy | Restart the session |
| "skill not found" when one skill calls another | Dependency not installed | See the dependency graph above |
| Skill loads but does nothing | Folder/`name` mismatch | Run `python3 tools/validate_skills.py` |
| Jira steps fail with 401/403 | Missing or stale `.env` credentials | Regenerate the Jira API token |
