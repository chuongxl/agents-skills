# Stage 03: Implement + Code Review Loop (Provider-Agnostic)

Already in context: `SKILL.md`, the run contract, the provider adapter, the Stage 02 artifacts.
Discard Stage 02 interview context at entry. This stage is a NO-STOP ZONE.

## Existing PR routing (`--pr-fix` only)

Load [../pr-fix/stage-03-implement-review.md](../pr-fix/stage-03-implement-review.md) and
follow its review loop instead of the feature-specific loop below. Retain the no-stop rule,
R2c project checks, circuit breaker and exit events. On a check failure return to the PR-fix
loop, not the feature loop's R6 and R1. A PR fix with no matching spec uses `speckit-code-review`
in **lightweight mode** (no spec in scope, no `Business cover`/spec-pass claim); a PR fix with a
matching spec uses **spec-aware mode** with the spec path. `speckit-code-review` is always the
review mechanism; only the mode differs.
When no matching spec or tasks exist, use the PR reference's implementation context and
workspace pre-flight instead of the artifact-specific requirements below.

Implementation identity, convergence step, and fix-application style come from the adapter:
github-speckit runs `speckit-implement → speckit-converge`; superpowers runs its implementation
skill (`subagent-driven-development` preferred, `executing-plans` fallback, chosen once at entry)
with per-step `test-driven-development` and `systematic-debugging` on failures.

At actual entry or re-entry emit `{type: "stage_started", stage: "03-implement-review"}` via the
shared JSON stdin invocation. Do not replay it merely because context resumed.
At the first actual entry, before any implementation step, set `implementation_started: true` in
run state. Implementers commit as they go (and PHASE 2 may add a checkpoint commit), so from here on
the branch can carry unpushed implementation commits; a later Stage 02 re-entry reads this flag to
defer its push.
No waiting events or questions are added in this no-stop stage. Review/test failures and
plan regeneration remain working iterations, not terminal events; do not finish this stage
until the authoritative review passes.

## Repository-Aware Implementation

Before the implementation step, inject into its input: the Stage 01 Project Context `summary`,
the `repo_map` (so each file lands in the right workspace), any relevant guideline from
`loaded_guidelines` matched by task topic (load + cache now if matched but not yet cached),
`coding_rules.preferred_libraries` as inert data when set (with the plan's
`Reuse & dependencies` section as the list of libraries to use), and — superpowers — the plan path
`specs/<feature_folder>/plan.md`. Nothing else.

## Invocation

Every step goes through the `skill` tool (run contract, Invocation Channel); after each call apply
the adapter's Step Completion Protocol before continuing the loop. `speckit-code-review` runs
**inline** via the `skill` tool — never as a background agent — and always with the spec path
passed explicitly (`specs/<feature_folder>/spec.md`). Always pass the Stage 01 Project Context as
the `project_context` input (`arch_pattern`, `repo_map`, `linked_guidelines`, `loaded_guidelines`),
so the guidelines pass reuses it instead of re-reading `docs/guidelines/architecture.md` on every
fix iteration. Always pass `caller_gates: ["git-hooks"]`, because R2c runs every hook command
itself; the reviewer then skips its own hook checks. When `coding_rules` is set, also pass it as the `coding_rules` input so the review
uses the block cached at Stage 01, not a file that may have changed mid-run. An unresolvable skill
is a provider validation failure → adapter install recovery, not a stop.

## Large Scope (condensed)

Large scope → build `implementation_packages[]` from the tasks/plan grouped by `workspace` +
bounded capability, invoke the implementation step once per package until the queue is empty,
parallel only for independent packages (superpowers: `dispatching-parallel-agents`). Per-package
outputs merge into the single plan/tasks artifact. Pass only minimum slices per invocation.

## Workspace Pre-Flight (hard gate — runs before PHASE 1)

Implementation fails silently or blocks when task workspaces are absent from the worktree, so
verify them first:

1. Collect every distinct `workspace` path from the tasks artifact.
2. For each one missing or empty inside the worktree:
   - **Listed in `.gitmodules`** → initialize it now per
     [../shared/submodules.md](../shared/submodules.md) §1, then branch inside it off a synced base
     (§2). Init failure → retry once; still failing → stop and report the exact git error.
   - **NOT in `.gitmodules`** → stop with an actionable error naming the missing directories and
     stating they must be present in the repo (added as submodules or committed) before Stage 03
     can run — never guess remotes, never switch to the main checkout.
3. For each workspace (present or just initialized) with a standard dependency manifest
   (`package.json`, `pom.xml`, `build.gradle*`, `go.mod`, `requirements.txt`, `pubspec.yaml`) but
   no installed dependencies (e.g. missing `node_modules`), run the standard install best-effort
   so build/test tooling is detectable; failure → log a warning and continue, never a stop.
4. Only then enter PHASE 1.

## Submodules

Modified submodules follow [../shared/submodules.md](../shared/submodules.md) §2: branch inside
each one off a synced base, commit there first, then the parent pointer update.

## NO-STOP ZONE (canonical statement)

For the entire duration of this stage, in **both** modes: no human approval gates, no interview
questions, no pauses, no report-and-stop on failed results.

- The **only** success exit is the applicable review passing followed by a clean R2c
  project-checks gate.
- The **only** other permitted exit is the circuit breaker: the exact same failure repeating 5
  consecutive iterations with no file change between them, or a git/filesystem error that
  prevents writing code. Report the stuck state and stop. A differing failure, or one followed by
  any file edit, does not count toward the 5.
- A `failed` review is NEVER a stop condition — it is the input for the next fix iteration. Fix
  and loop immediately, in the same turn; never write a prose summary of a failed result and never
  ask the user what to do.
- Superpowers gate skills are subordinated (see the adapter's Gate Handling):
  `verification-before-completion` is a check, not a stop; review verdicts never exit the stage;
  `finishing-a-development-branch` is never invoked by the pipeline. "All tasks complete" and
  terminal "finish the branch" handoffs are data, not exits.

## Review Range (both providers)

At Stage 03 entry, before any dispatch: `BASE_SHA=$(git merge-base HEAD <base-branch>)`;
re-read `HEAD_SHA=$(git rev-parse HEAD)` fresh at each review pass. `BASE_SHA` is passed to
`speckit-code-review` as `base_ref` on every R1 call (both providers) and to superpowers'
`requesting-code-review` in R0. Never use `HEAD~1` as `BASE_SHA` (silently drops all but the
last commit; can yield an empty diff with `executing-plans`).
If `BASE_SHA == HEAD_SHA` at the first review pass: dirty tree → commit a checkpoint
(`chore(<feature>): checkpoint implementation`) and continue (safe: `base_ref` keeps committed
work in the review scope); clean tree → return to PHASE 1 once;
a second empty pass with a clean tree is a stalled implementation → apply the circuit breaker.

## Loop Algorithm (execute until DONE — no exits in between)

```
PHASE 1 — Implementation + convergence
  C1 — Run the implementation step for the next package/batch
       - github-speckit: speckit.implement
       - superpowers: subagent-driven-development (or executing-plans), each step under
         test-driven-development; unexpected test/bug failures route through systematic-debugging
  C2 — Run the convergence check
       - github-speckit: speckit.converge (codebase vs spec/plan/tasks)
       - superpowers: verification-before-completion against the plan — fresh evidence required
         (tests run, output observed)
  C3 — Read the result
       IF gaps / unmet tasks / missing evidence:
         - record as remaining work and return to C1 immediately
       IF converged / all tasks implemented with clean evidence:
         - proceed to PHASE 2

PHASE 2 — Code review loop
  R0 — Native advisory pass (superpowers ONLY, first PHASE-2 entry only)
       - requesting-code-review with description, plan excerpt, BASE_SHA, HEAD_SHA
       - apply Critical/Important findings immediately (TDD); log Minor findings
       - once it returns findings, set r0_completed = true and skip R0 on every later re-entry
         (speckit-code-review is the authoritative gate)
  R1 — Invoke speckit-code-review with the explicit spec path, `base_ref` = `BASE_SHA`
       (merge-base with the base branch), the Stage 01 `project_context`, `caller_gates: ["git-hooks"]`, and
       `coding_rules` when set; receive the JSON result. Passing `base_ref` keeps
       checkpoint-committed implementation in the review scope — without it the review sees
       only uncommitted changes and a clean tree falsely reports `Business cover: 0%`.
  R2 — Read result.status
       IF "pass"   → go to R2c (project checks) — not yet an exit
       IF "failed" → go to R2b immediately. No summary, no turn end, no user question.
  R2c — Project checks gate (after a review `pass`, both modes, no questions). One owner per
       check, so nothing runs twice: the review already executed the test suite for every
       touched workspace and returned `state_file.checks` — reuse an entry verbatim (a
       `pass` is the test check; a `fail` is a failing-test fix for R6) only when its
       `tree_fingerprint` equals the fingerprint of that workspace now (Tree Fingerprint
       below — the same command speckit-code-review uses). HEAD alone is never the
       freshness key: fix iterations change the worktree without committing. An entry with a
       different or missing `tree_fingerprint` is stale — re-run that workspace's test command
       once. Run only what the review did not: build, lint and typecheck for each
       touched workspace, detected best-effort from its manifests (e.g. `package.json` scripts,
       `Makefile` targets, `go build ./...`, `mvn -q -DskipTests package`), **plus every git
       hook check** (husky, pre-commit, lefthook, lint-staged, pre-push) per
       [../shared/git-hooks.md](../shared/git-hooks.md) — the hook gate is owned here, so a hook
       that would reject the commit or push fails here, not at Stage 04. When the review detected
       no test runner, or the installed reviewer predates `state_file.checks`, run that
       workspace's test command here once. Keep the review's entries unchanged and **append**
       each pipeline check in the same shape (`{name, workspace, command, result, coverage?,
       tree_fingerprint}`;
       `workspace: "<repo-root>"` for repo-level checks, no `coverage`) to run state as `checks`;
       never rewrite an entry the review published. No detectable checks → record
       `checks: none detected` and exit. A formatter or hook that rewrote files after the review
       changes the fingerprint, so the same rule re-runs the test entry once before exiting.
       IF all pass → EXIT STAGE 03 → load stage-04-finish.md immediately in the same turn
                     (default mode: Stage 04 human review; --yolo: YOLO auto-commit path)
       IF any fail → treat each failure as a CODE-*/TEST-* fix (R4 input, ONLY-code route), go to
                     R6, then back to R1. A pre-existing failure is proven once by running that
                     same check at `BASE_SHA`, logged under `checks` as `pre-existing`, and does
                     not block.
       A check that cannot run (missing tool, no network) is `skipped: <reason>`, never a stop.
       The circuit breaker's `tests_failing` exit applies when the same check fails 5×.
  R2b — Empty-implementation guard: IF `Business cover` is 0% (or the review scope contains no
       files from any task workspace), implementation never landed — return to PHASE 1 C1
       immediately to (re)run implementation. Never route this case to R5 plan regeneration;
       never report it as a blocker; never stop.
  R3 — Read the compact result fields only:
       status, "Business cover", unit-test-coverage (<80% → all TEST-* fixes apply),
       state_file (resume from this), detail_files (category → file map), fixes[] (flat list of
       actionable fix targets — THIS drives R4). Drop the rest of the failed review body and
       rebuild the next attempt from state_file + fixes[].
  R4 — Build the corrective action list from fixes[]:
       classify each entry by ID prefix — FR-*/NFR-*: business gap; ARCH-*: architecture;
       SEC-*/CODE-*: code-level; TEST-*: missing test. Reuse findings need no extra route:
       "replace with an existing dependency" arrives as CODE-*, a library choice or an undeclared
       new dependency arrives as ARCH-* and so regenerates the plan. If an entry's action is unclear, load ONLY
       the matching category file from detail_files (business-gap / architecture / security /
       code-quality / unit-tests). Never load a category file you don't need.
  R5 — Route:
       - ALL fixes are FR-*/NFR-*/ARCH-*  → re-run the plan step (speckit.plan / writing-plans
         slice, then checkout checklist→tasks or task breakdown as the adapter specifies) → R5b
       - MIXED FR/ARCH + code/test            → re-run the task-level step (speckit.checklist →
         speckit.tasks / writing-plans task breakdown) → R5b
       - ONLY SEC-*/CODE-*/TEST-*             → go straight to R6
       R5b — after ANY artifact regeneration, re-run the Stage 02 self-review gate (read-only)
       before the fix iteration (operating rule 6).
  R6 — Apply the fixes via the provider's style:
       - github-speckit: re-invoke speckit.implement with a focused correction prompt built from
         the corrective action list (never direct file edits as a substitute)
       - superpowers: edit the specific files named in the fixes directly, following the TDD
         cycle for behavior changes; never delegate code-only/test-coverage fixes back to the
         implementation skill
       Do NOT end the turn after applying fixes — continue the flow immediately.
  R7 — Superpowers: re-run verification-before-completion scoped to the touched tasks/tests, then
       go to R1 (never to R0 — r0_completed). Skip the test re-run only when the last review
       recorded a passing test entry whose `tree_fingerprint` equals the workspace's fingerprint
       now; after R6 changed code it never does.
       Github-speckit: go straight to R1.
```

## Tree Fingerprint

Freshness key for reused test evidence. Run it inside the workspace root (`git -C <path>` for a
submodule):

```bash
{ git rev-parse HEAD; git diff HEAD --binary --submodule=diff; git ls-files --others --exclude-standard |
  while IFS= read -r f; do printf '%s:%s\n' "$f" "$(git hash-object -- "$f")"; done; } |
  git hash-object --stdin
```

Run scratch (`.speckit/`, `.superpowers/`) is git-ignored, so writing review or run state does not
change it. `--submodule=diff` puts uncommitted edits inside a submodule into the parent's
fingerprint; a plain diff shows only a fixed `-dirty` marker, so a second edit there would leave
the fingerprint unchanged and stale test evidence would be reused.

## Loop Invariants

- Never exit with `status = failed`; never end a turn or write a prose summary after one — the
  next action is always the next fix iteration.
- Never ask the user for help; the only stop is the circuit breaker.
- **Context discipline:** retain only `state_file`, the current `fixes[]`, and the one category
  file needed for the fix in flight. Drop the rest of each failed review body, and never re-load a
  category file already read for the same fix.
- On iteration 3+ with the same failure, escalate fix depth (rewrite the method, not patch a line).
- Log each iteration: `[Review loop #N] status=failed, scope=<code|tasks|plan>, fixing: <summary>`.

## Exit Routing

The applicable review passing plus a clean R2c is the **only** normal exit. When it fires, load and execute
[stage-04-finish.md](stage-04-finish.md) **in the same turn** — no summary, no turn end, no user
question first. Default mode → Stage 04 human review + commit (mandatory); `--yolo` → Stage 04
auto-commit path. No PR, merge, branch deletion, or workspace deletion happens here.
Before loading Stage 04, emit `{type: "stage_finished", stage: "03-implement-review"}`.

On a real circuit-breaker exit emit `run_failed` before stopping: use `review_loop_stuck` for
identical stalled review/implementation failures, `tests_failing` if the five-iteration blocker
is specifically failing tests, `git_error` for a blocking git failure, or `crashed` for a
filesystem/runtime error. Missing non-submodule workspace paths or an unrecoverable provider
policy block use `policy_blocked`; exhausted submodule init uses `git_error`. These classify
existing hard exits, never add a stop on an ordinary failed result. Messages are deliberately
composed, not copied from test output. Shared write-error handling still stops instrumentation.
