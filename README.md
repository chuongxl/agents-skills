# agents-skills

A collection of reusable, production-grade skills for software engineering workflows. These skills provide consistent, efficient task execution across development, testing, security, and documentation workflows.

## Purpose

This repository contains skill definitions for common engineering tasks:
- **Security scanning** — comprehensive vulnerability and secret detection
- **Spec-driven delivery** — end-to-end pipeline from requirements to implementation
- **Code review** — deep line-by-line review against specifications
- **Jira integration** — fetch and convert Jira tickets to Speckit-ready specs, or create/update Jira issues directly from natural language

Each skill is designed to work across multiple platforms and coding agents.

## Quick Install

Copy the skill folder you need into your agent's skill location:

| Platform | Location | Example |
|----------|----------|---------|
| GitHub Copilot | `.github/skills/` (in your repo) | `cp -r job-security-scan .github/skills/` |
| Claude Local | `~/.claude/skills/` | `cp -r job-security-scan ~/.claude/skills/` |
| Antigravity | `~/.gemini/config/skills/` (or repo `.agents/skills/`) | `cp -r job-security-scan ~/.gemini/config/skills/` |
| Local | `~/.agents/skills/` | `cp -r job-security-scan ~/.agents/skills/` |

After copying, restart your IDE or agent session to discover the skill.

Full instructions, dependency graph, prerequisites, and troubleshooting:
**[docs/INSTALL.md](docs/INSTALL.md)**.

## Skills Overview

### Security & Compliance
- **job-security-scan** — Scan repositories for vulnerabilities, secrets, and misconfigurations using industry-standard tools (Gitleaks, Trivy, Semgrep, Hadolint, OSV-Scanner, TruffleHog)

### Spec-Driven Delivery
- **speckit-auto** — End-to-end delivery pipeline from requirements to implementation, with automatic code review, optional verification, and PR creation
- **speckit-code-review** — Deep code review comparing implementation against specifications

### Architecture & Understanding
- **how** — Explain subsystem architecture and runtime flow; can critique an architecture after explaining it
- **create-verification-skill** — Generate (or incrementally update) a project-local skill that launches an app, drives a feature, and captures evidence

### Operations & Automation
- **factory-loop** — Run a Jira + GitHub software-factory operator loop for any repository and tech stack; routes work to `agentops-client` agents or implements/fixes it directly when none are given

## Comprehensive Skills Table

| Skill | Description | Install Path | Compatibility | Triggers | Status |
|-------|-------------|---------------|----------------|----------|--------|
| [job-security-scan](./job-security-scan/README.md) | Comprehensive multi-tool security scanner. Combines Gitleaks, Trivy, Semgrep, Hadolint, OSV-Scanner, TruffleHog. Produces structured HTML reports with severity filtering and VS Code deep-links, compares each run with the last, independently verifies serious findings, and has an opt-in agent-driven deep audit (`--audit`) for logic flaws scanners miss. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, Antigravity, Local | "scan for vulnerabilities", "check for secrets", "security audit", "security pipeline" | v4.0.1 |
| [speckit-auto](./speckit-auto/README.md) | End-to-end spec-driven delivery orchestrator with structured run events. Runs intake, spec creation, design, implementation, code review loop, commit, and gated publication of a PR ready for review. Supports `--yolo` mode for zero-human automation. Setup writes library-reuse coding rules into the project `AGENTS.md`. Requires Node.js >=22.13. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, OpenCode, Antigravity, Local | Requirement text, `--issue <jira-or-github-issue-url>`, `--pr-fix <pr-url>`, `--yolo`, `--integration`, `--run-id <uuid>`, `--worktree <path> --branch <name>` | v0.16.4 / Alex Nguyen |
| [speckit-code-review](./speckit-code-review/README.md) | Spec-aware code review gate (full spec-to-code validation with coverage %, business gaps) or lightweight diff review when no spec is in scope (no spec-coverage claims). Produces JSON with code quality, security, architecture, and unit test findings; flags reinvented library code and undeclared dependencies when the project `AGENTS.md` opts in. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, OpenCode, Antigravity, Local | "speckit code review", "review with spec", "spec coverage audit" | v0.4.1 / Alex Nguyen |
| [how](./how/README.md) | Explains subsystem architecture and runtime flow at onboarding depth; can critique the architecture it just explained. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, Antigravity, Local | "how does X work", "walk me through...", "which package owns this" | v0.1.0 / Alex Nguyen |
| [create-verification-skill](./create-verification-skill/README.md) | Generates a project-local verification skill that launches the real app, drives a feature, and captures evidence; supports incremental updates to an existing generated skill's feature map. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, Antigravity, Local | "make a control skill for this repo", "/create-verification-skill" | v0.1.0 / Alex Nguyen |
| [factory-loop](./factory-loop/README.md) | Runtime-neutral operator loop for any GitHub repo and Jira project, built on `speckit-auto`, `speckit-code-review`, `how`, and `create-verification-skill` (optional: ticketpilot.dev). Setup collects the repo, `agentops-client` names, GitHub CLI auth, and Jira MCP access, detects the target stack, then triages PRs, answers readiness blocks, flags stuck tickets, checks merged work, and assigns tickets under the open-PR limit — or implements tickets and fixes PRs itself when no agents are given. | `.github/skills/` or `~/.agents/skills/` | GitHub Copilot, Claude, OpenCode, Antigravity, Local | "factory loop", "run the factory", "operate the agents", "/factory-loop" | v0.2.0 / Alex Nguyen |

### Companion configuration

[speckit-companion-extension](./speckit-companion-extension/README.md) is not a
skill — it holds VS Code settings that point the Spec Kit companion extension at
a `superpowers`-based workflow.

## Repository Layout

```
<skill-name>/                    one folder per skill, each with SKILL.md + README.md
docs/INSTALL.md                  installation, dependencies, troubleshooting
SKILL_SPEC.md                    the contract every skill must satisfy
tools/validate_skills.py         the validator that enforces it
tools/test_validate_skills.py    self-tests for the validator
.github/workflows/               CI that runs the validator on every push and PR
```

## Validation

Every skill is machine-checked against [SKILL_SPEC.md](SKILL_SPEC.md):

```bash
python3 tools/validate_skills.py              # all skills
python3 tools/validate_skills.py --skill speckit-auto
python3 tools/validate_skills.py --json       # machine-readable
python3 tools/test_validate_skills.py         # self-test the validator
```

The validator needs nothing beyond Python 3.9+, and checks that:

- frontmatter parses and carries only the keys the spec allows
- `name` matches the folder name, in lowercase kebab-case
- `description` is 40–1024 characters
- `metadata.author` is present and `metadata.version` is semver-ish
- `README.md` exists in every skill folder
- every relative Markdown link resolves (links inside code blocks are ignored)
- the version in the table above matches each skill's `SKILL.md`

CI runs the same checks on every push and pull request via
[validate-skills](.github/workflows/validate-skills.yml).

## Contributing

When adding or updating skills:

1. **Read [SKILL_SPEC.md](SKILL_SPEC.md)** — it defines the required folder layout and frontmatter
2. **Create a `SKILL.md` file** in the skill directory with the required frontmatter
3. **Create a `README.md` file** alongside SKILL.md with comprehensive documentation (500–1000 words)
4. **Structure your README** with: Overview, Quick Start, Features, Installation, Compatibility, Examples, Configuration, Troubleshooting
5. **Add a row to the skills table above**, with a version matching your `SKILL.md`
6. **Run `python3 tools/validate_skills.py`** and confirm a clean pass before opening a PR
7. **Test the skill** across intended platforms (GitHub Copilot, Claude, local)
8. **Keep SKILL.md as the source of truth** — README expands on it

For new security skills, add test configurations to prevent false positives.
For new spec-delivery skills, ensure compatibility with all supported integration providers.

## License

[MIT](LICENSE)
