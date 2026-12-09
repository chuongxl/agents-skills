# AGENTS.md

Collection of self-contained, installable skills for coding agents (a folder with `SKILL.md` = one skill), plus validation tooling. No application code, no build/dev server. Skills are installed by copying a folder into an agent's skill directory, so each skill must stay fully self-contained.

## Must pass before commit / PR

```bash
python3 tools/validate_skills.py        # validates every skill against SKILL_SPEC.md (exit 0 required)
python3 tools/test_validate_skills.py   # self-tests for the validator
```

CI (`.github/workflows/validate-skills.yml`) runs both, plus `bash -n` on `*.sh` and `python3 -m compileall -q tools */scripts`. Stdlib-only tooling — never add a third-party dependency to `tools/`.

## Skills

- `speckit-auto` — orchestrator; depends on `speckit-code-review` +
  `create-verification-skill` being installed
- `speckit-code-review`, `jira-issue`, `job-security-scan`
- `how`, `create-verification-skill` — standalone; `create-verification-skill` is also a
  `speckit-auto` install dependency (Stage 05, conditional on the `--integration` verification
  opt-in)

Not skills: `tools/`, `docs/`, `test-case/`, `speckit-companion-extension/`. Do not add a `SKILL.md` to `speckit-companion-extension/` — the validator would then treat it as a skill.

## Frontmatter contract (SKILL_SPEC.md, machine-enforced)

- `SKILL.md` must open with `---` YAML frontmatter. Allowed top-level keys only: `name`, `description`, `compatibility`, `metadata`, `license`, `allowed-tools`. Unknown keys fail.
- `name` must equal the folder name (lowercase kebab-case); `description` 40–1024 chars; `metadata.author` required; `metadata.version` must be `MAJOR.MINOR[.PATCH]`.
- The validator ships its own minimal YAML parser (no PyYAML). Keep frontmatter to scalars, quoted scalars, block scalars (`|` / `>`), inline lists, and one level of nested maps. Exotic YAML may silently mis-parse.
- Root `README.md` skills-table badge `vX.Y.Z` must equal `metadata.version` in the matching `SKILL.md` (mismatch = error; unlisted new skill = warning only).

## Links

Every relative markdown link in `SKILL.md`, `README.md`, and `references/**` must resolve and must stay inside its own skill folder (self-containment — a skill is copied out on install). `../` is allowed while still inside the folder. Links in fenced code blocks and inline backticks are ignored. Refer to other skills by name in prose, never by link.

## Gotchas

- `speckit-auto` reads Jira issues only through a connected Atlassian MCP server and GitHub issues only through a connected GitHub MCP server; the tracker is inferred from the `--issue` URL. It never reads Jira credentials from `.env`. `jira-issue` keeps its own `.env` fallback (`JIRA_URL`, `JIRA_USERNAME`, `JIRA_API_TOKEN`) — never print them.
- `speckit-code-review` is invoked as a **skill** (its strict JSON verdict must come back in-band), never as a background task agent.
- `speckit-auto` resolves its provider only from repo-local `.speckit/integration.json` (no global state, no first-run prompt; missing file → stop and direct the user to `/speckit-auto --integration <provider>`). Provider is fixed for the whole run — never infer it from repo contents. The same file's `verification` field (added at `--integration` setup time) gates Stage 05; absent or `false` → Stage 05 is skipped, never assumed enabled.
- `speckit-auto --integration` also writes a managed coding-rules block into the **target project's** root `AGENTS.md` (template `speckit-auto/assets/coding-rules.md`, writer `speckit-auto/scripts/agents-rules.mjs`, opt-out `"coding_rules": false`). The marker line `speckit-auto:coding-rules:start vN` is a contract shared with `speckit-code-review`; consumers must use `agents-rules.mjs check` and activate only on a valid, supported block — never on a bare marker. Change the marker in both skills or neither, and bump the `vN` in the template whenever its rules change.
- Gitignored runtime state/scratch: `speckit-auto/.state/`, `.superpowers/`, `.speckit/`, `.security-scan-results/`, `security-run-*/` (job-security-scan run folders).
- Manual test cases for `speckit-auto` live in `test-case/speckit-auto/test-cases.md`; there is no automated test framework for skill behavior.
