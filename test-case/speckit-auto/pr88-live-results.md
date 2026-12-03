# PR 88 live provider tests

Run date: 2026-12-02. Both .NET 10 samples completed the real six-stage pipeline on
Copilot CLI, including provider skills, in-band `speckit-code-review`, application
verification, commits, pushes, spec completion, and private draft PR publication.
The first attempts exposed failures; the final results below include their remediation.

## Projects and final results

| Case | Sample source | Provider | Private test PR | Final checks |
|---|---|---|---|---|
| A | [xandertaylorx/taskr](https://github.com/xandertaylorx/taskr), terminal todo app | `github-speckit` | [chuongxl/pr88-todo-a-speckit#1](https://github.com/chuongxl/pr88-todo-a-speckit/pull/1) | Review passed; 62 tests and formatting passed; 28 mapped criteria met, with 27 real CLI subprocess records |
| B | [KevStatic/MinimalisticTodoApp](https://github.com/KevStatic/MinimalisticTodoApp), MVC todo app | `superpowers` | [chuongxl/pr88-todo-b-superpowers#1](https://github.com/chuongxl/pr88-todo-b-superpowers/pull/1) | Review passed; 16 export tests passed; 8 live HTTP criteria met; full suite retained 3 upstream failures |

Both sources are MIT licensed; their licenses remain in the cloned test repositories.
Source revisions were `fe85a9e50386e85f8c76b034b268b99cc9e79e46` for A and
`9f579d2cb9413deaec6f7b6c8e89f1be4c3a7eaa` for B.

The tested skills were copied from PR 88 head
`18f8f4ebed02427d6effce395b908910948df8d2` into isolated `COPILOT_HOME` directories.
The nested-manifest setup correction was tested separately in a fresh host before
being added to this PR. Personal installed skills were not overwritten.

Runtime: Copilot CLI 1.0.118, Node 24.14.0, workspace-local .NET SDK 10.0.404.
Spec Kit 1.4.0 was installed from the pinned commit in `references/providers/pins.md`
using isolated UV directories. Superpowers 7.0.2 was installed through the Copilot
marketplace into the isolated home; marketplace installation is not immutable-pinned.

## Fixture preparation and setup

- Both fixtures deliberately declare CsvHelper 33.1.0 **before integration** to test
  reuse of an existing production dependency, rather than approval of a new one.
- A's upstream baseline passed 50 tests. Fixture preparation only added CsvHelper.
- B's SQL Server default remains unchanged. An explicit `Verification__UseSqlite=true`
  switch enables a fresh SQLite database for local verification. Three missing
  `SaveChangesAsync` calls in upstream create/edit/toggle use cases were repaired in
  a separate fixture commit before the feature pipeline. Real HTTP CRUD and SQLite
  readback proved that repair. None of these fixture changes modify this skills repo.
- B has three upstream failing tests: two long-title validation cases and
  `DeleteTodo_SoftDeletesTodo`. They were reproduced at the feature's base commit
  `37d35972c332992996f4f3be778309e23b3f0a37`; they were not repaired for CSV export.
  Existing NuGet audit warnings also remain. The sample is not a production recommendation.

Setup commands were `/speckit-auto --integration github-speckit` for A and
`/speckit-auto --integration superpowers` for B. The user approved both implementation
verification and unattended launch; those answers were supplied to the noninteractive
hosts. Both persisted `coding_rules`, `verification`, and `verification_yolo` as `true`.

Each setup generated and proved its verification skill and invoked the actual bundled
`agents-rules.mjs` helper. A reported `created`; B reported `appended` and preserved
its original project instructions byte-for-byte. Both subsequently reported `unchanged`.
Setup commits were promoted to each private repository's base branch before feature runs.
A used a fresh host to invoke `speckit-constitution` after installing Spec Kit.

## Sample requirements

### A: terminal CSV export

Add `taskr export --format csv`, writing all tasks to stdout with exact columns
`Id,Title,Done,Due,Priority,Tags`, ascending numeric IDs, lowercase booleans/priorities,
ISO dates, normalized semicolon-separated tags, CRLF records, standard CSV escaping,
and Unicode preservation. Empty storage emits only the header. Invalid arguments fail
on stderr without changing storage. Prefix formula-leading title/tag cells with an
apostrophe. Preserve existing commands, document the command, add regressions, and
reuse the already-declared CsvHelper.

Full requirement and plan:
`specs/001-taskr-csv-export/spec.md` and `plan.md` in A's private PR.

### B: MVC CSV download

Add an Export CSV link and `GET /Todo/ExportCsv`, returning UTF-8 `todos.csv` with
`Id,Title,IsCompleted`, ascending IDs, all nondeleted tasks including completed ones,
and lowercase booleans. Support optional true/false completion filters; invalid values
return HTTP 400. Cover header-only empty output, CRLF, CSV escaping, Unicode,
formula-prefix protection, and read-only database behavior. Preserve MVC/application
boundaries, reuse TodoService and CsvHelper, document the feature, and add regressions.

Full requirement and plan:
`specs/001-todo-csv-export/spec.md` and `plan.md` in B's private PR.

## Coding-rule results and PR correction

Both Stage 01 runs logged `coding rules: v1`. Both plans contain
`Reuse & dependencies`, name CsvHelper and existing modules, and add no production
dependency. Implementations use `CsvHelper.CsvWriter`, not handwritten CSV escaping.
The managed rules and existing instructions survived provider planning, implementation,
and review unchanged.

The first A setup **missed the Preferred libraries table** because its project files
are nested under `src/` and `tests/`, with no root manifest. This PR now explicitly
requires recursive manifest discovery, includes CSV as a concern, and checks that
eligible dependencies produced a table before committing.

A fresh setup-only regression against that same layout found CsvHelper and xUnit,
appended the table without altering prior `AGENTS.md` bytes, and committed only
`AGENTS.md` as `328a7a4`. A second real setup invocation reported `unchanged`, preserved
the table, and made no commit. The validated table was synced to A's base and feature
branches. T43 now includes this nested .NET layout.

## Failures, recovery, and delivery

| Attempt | Run UUID | Actual result |
|---|---|---|
| A feature | `6a3524eb-f309-4392-afdd-e23ae12abe93` | All stages reached; review passed, but Stage 05's ad-hoc Bash helper failed with `name: unbound variable`. YOLO correctly published an `UNVERIFIED` draft, not a verification-pass claim. |
| A existing-PR fix | `8bd1d07d-ffe8-4829-86f6-771b87b814c0` | Replaced fragile shell driving with a shipped stdlib Python acceptance helper. Stage 05 re-entered the implementation loop once, then passed. Updated the existing PR; emitted `pr_updated` and `run_completed`. |
| B feature | `a2f4d7a8-ef4a-4eb8-945f-1e944e8725fc` | Review and live verification passed, but Stage 06 emitted `run_failed/policy_blocked` because new evidence was inside the Git working tree. No PR was created on this failed attempt. |
| B fresh retry | `36013484-2ae6-4b10-9a58-dc46d54fd401` | After human-approved evidence relocation and verifier repair, reused the same feature. One environment retry added run-local TMPDIR to the scrubbed .NET launch. All stages completed, the original spec was marked completed, and the draft PR opened. |

A's Python helper captures actual CLI argv, stdout/stderr bytes and exit codes, checks
JSON persistence, CSV bytes/values, empty output, six invalid invocations, and existing
add/list/done/undo/remove/clear behavior. An independent rerun passed. Arbitrary stored
ID ordering is additionally tested with nonsequential IDs in the application regression;
the real CLI only allocates increasing IDs.

B's live proof uses public create/toggle/delete/export routes, rendered-link checks,
raw response bodies and headers, and identical before/after SQLite snapshots.
The four formula prefixes, Unicode/embedded-newline fields, both completion filters,
invalid/empty filters, and empty export were exercised. Its public delete physically
removes a row; a separately documented isolated deleted-row fixture tests exclusion
without claiming the public route soft-deletes.

The original 104 B evidence files were moved outside Git only after user approval.
A tar-stream SHA256 comparison before and after relocation matched
`820a699b52a8db6ee664d8e2f95cb70b0cc701c4e08b80e166884b462d312eab`.
Fresh B evidence contains 141 files. Feature-run evidence was preserved, not committed.
Applications and run-owned scratch databases/files were cleaned up.

Pipeline delivery heads were `03fe475` for A's successful PR fix and `83bd609` for B.
Final fixture heads are `1ef4b36` and `8fda627`, respectively: post-run changes only
sync A's validated library table and print B's evidence path for shell handoff.
Diff checks confirmed no product/test changes after the verified delivery heads.
Both PRs remain draft; neither upstream sample repository was pushed or modified.

## Validation and limits

Independent checks passed A's 62 tests, formatting, and real CLI acceptance helper,
plus B's 16 export tests and unchanged `AGENTS.md`/tracked `todo.db`.
The producer's `validateRunEvent` accepted every recorded event; per-run sequences,
terminal boundaries, all six stages, and actual PR URLs were also checked.

Repository validation:

```bash
python3 tools/validate_skills.py
python3 tools/test_validate_skills.py
node --test tools/test_agents_rules.mjs tools/test_run_events.mjs
GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.bareRepository GIT_CONFIG_VALUE_0=all \
  python3 tools/test_pr_fix_flow.py
git ls-files -z '*.sh' | xargs -0 -n 1 bash -n
python3 -m compileall -q tools */scripts
git diff --check
```

The PR-fix simulation needed the process-local Git setting above because this machine
otherwise rejects its temporary bare repositories. No global Git setting was changed.

Coverage is Copilot CLI and YOLO mode, with both providers and an existing-PR recovery.
It is not the entire manual matrix: Jira intake, default-mode human checkpoints,
Claude/OpenCode hosts, the CSV-parsing variant of T49, negative reuse/dependency cases
T50-T51, and the no-rules case T52 were not exercised. Raw host transcripts remain local;
the private PR bodies and this report contain curated results instead.
