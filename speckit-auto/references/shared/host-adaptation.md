# Shared: Host Lookup (load on demand)

Load **only** when a step needs a host-specific value that the SKILL.md entry dispatch didn't
already fix: the ask-tool name at a human checkpoint, the `specify init` host key during install
recovery, or the on-disk skill directories during an availability probe. The host is detected once
at entry and fixed for the whole run.

| Aspect | GitHub Copilot | Claude Code | OpenCode | Hermes Agent | Antigravity |
|--------|----------------|-------------|----------|--------------|-------------|
| Skill dirs | `~/.agents/skills/`, `.agents/skills/`, `.github/skills/`, `~/.copilot/skills/`, `~/.copilot/installed-plugins/<marketplace>/superpowers/skills/` | `~/.claude/skills/`, `.claude/skills/` | `~/.config/opencode/skills/`, `.opencode/skills/`, plus `.claude/skills/` / `.agents/skills/` | `~/.hermes/skills/` (bind-mounted as `/opt/data/skills/` in Docker) | `~/.gemini/config/skills/`, `.agents/skills/` (also `.agent/skills/`, `_agents/skills/`, `_agent/skills/`, walked up to the git root), plus `~/.agents/skills/` |
| Tool names | `bash glob grep view create edit skill ask_user` | `Bash Read Edit Write Glob Grep Skill AskUser` | `bash glob grep view create edit skill question` | `terminal read_file write_file patch search_files skill_view` | host-native equivalents (terminal/file/skill tools); do not refuse because names differ |
| Ask tool (default mode) | `ask_user` | `AskUser` | `question` | plain chat message in the session; user approves via a Slack button, `!approve`/`!deny` in the thread, or a reply in the desktop app | plain chat message in the session; wait for the user's reply (no dedicated ask-tool call assumed) |
| Flags arrive via | slash-command body | slash-command body / `$ARGUMENTS` | the natural-language trigger message | the natural-language trigger message (e.g. `@hermes start DEMO-42 --issue <url>` in a Slack thread, or a desktop message) | slash-command body / the natural-language trigger message (e.g. `/speckit-auto ...` or `agy -p "/speckit-auto ..."`) |
| Mid-run resume marker | the skill tool list in tool context | `<skill-context name="...">` | `<available_skills>` block | none needed -- Hermes sessions never rotate on timers; the same Slack thread / session id is the run | the running session / conversation context (no host-specific marker assumed) |
| `specify init` host key | `copilot` | `claude` | `opencode` | `hermes` | `agy` |

Never refuse to act because a tool is named differently from `allowed-tools` — the capabilities
are equivalent across hosts. On Hermes Agent and Antigravity, treat ask/approval as a plain chat
message and wait for the user's reply when no dedicated ask-tool call is available.

## Overlapping-Directory Tie-Break

Skill dirs overlap (`.claude/skills/` and `.agents/skills/` appear under more than one host), so
when the discovery directory alone is ambiguous, confirm from the tool surface:

- repo slash-agents under `.github/agents/` + a `copilot` CLI → **Copilot**
- a `Skill` tool (capital S) + `.claude/skills/` → **Claude Code**
- an `<available_skills>` block with `skill`-tool loading and no skill slash commands → **OpenCode**
- loaded from `~/.hermes/skills/` or `/opt/data/skills/`, with `terminal`/`read_file`/`patch`/
  `skill_view` tools and no `Skill`/`ask_user`/`question` tool present → **Hermes Agent**
- loaded from `~/.gemini/config/skills/` (or a workspace `.agents/.agent/_agents/_agent` skills dir
  under an Antigravity/`agy` session) and no Copilot/Claude/OpenCode/Hermes marker above applies → **Antigravity**

Still ambiguous → default to GitHub Copilot and note the assumption; the Stage 01 provider gate is
authoritative anyway because it probes actual repo files.
