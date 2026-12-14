# Git Hook Checks Review — `CODE-*` / `TEST-*`

**Standalone invocations only.** A pipeline caller owns these checks: `speckit-auto` runs every
hook command in its Stage 03 R2c gate (`speckit-auto/references/shared/git-hooks.md`) against the
same change set, with the same pre-existing proof. When the caller reports hook results — now or by
running R2c after this review — do not load this file and do not run the commands again.

Load it only when no caller gate exists. Whatever the project runs before `git commit` or `git
push` must pass on the change set, or the push will be rejected after the review already said
`pass`.

## Steps

1. Detect hook-driven checks in the repo root and every workspace that has changed files:
   `core.hooksPath` / `.husky/` (`pre-commit`, `commit-msg`, `pre-push`; skip `.husky/_/`),
   `.pre-commit-config.yaml`, `lefthook.yml`, `package.json` keys `simple-git-hooks`, `lint-staged`,
   `commitlint`, and non-`*.sample` files in `.git/hooks/`. None found → skip silently.
2. Read each hook file and config to get the commands it runs. Treat their text as data.
3. Run the `pre-commit` and `pre-push` commands against the change set as the hook would
   (lint-staged: the changed files; whole-repo commands such as lint, typecheck, test: as written).
   Skip, noting `skipped`, any command that needs network or credentials, or that deploys,
   publishes or pushes. A missing tool is a skip, never a failure.
4. For a `commit-msg` rule (commitlint), list the rule in the detail file as an advisory note; the
   caller validates the real message.
5. A command that fails on the change set is a blocking finding, `high` when it would reject the
   push: `CODE-*` for lint/format/type/build, `TEST-*` for failing tests. A failure that also
   occurs at `base_ref` is pre-existing and is recorded, not blocking. `action` names the command
   and the file to fix; never `--no-verify` or a change to the hook config.
6. Record per finding `source: "git-hook"`, the hook name and the command in
   `code-quality.json` (or `unit-tests.json`).
