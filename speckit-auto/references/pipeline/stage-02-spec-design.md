# Stage 02: Spec / Design (Provider-Agnostic)

Already in context: `SKILL.md`, the run contract, the provider adapter, Stage 01 output. Load
nothing else unless a step says to.

## Existing PR routing (`--pr-fix` only)

Load [../pr-fix/stage-02-spec-design.md](../pr-fix/stage-02-spec-design.md) and follow it
instead of the feature-creation steps, artifact-specific self-review and Entry Gate criteria.
Retain the structured boundaries, applicable approvals and project context wiring below.
When updating existing artifacts, apply their normal self-review; never require absent artifacts.

Stage order and per-step identity come from the adapter's Stage Skill Map: github-speckit runs
`specify → clarify → plan → checklist → tasks → analyze` in fixed order; superpowers runs
`brainstorming` (= specify + clarify) then `writing-plans` (= plan + checklist + tasks + analyze).
Never skip, bypass, or reorder in either mode.

Invoke each step via the `skill` tool (run contract, Invocation Channel). After every call apply
the adapter's Step Completion Protocol — never proceed until the current step's artifact is
confirmed on disk. An unresolvable skill is a provider validation failure → adapter install
recovery, not a stop.

## Structured boundaries and approvals

At actual entry emit `{type: "stage_started", stage: "02-spec-design"}` using the retained
helper and JSON stdin invocation. A context-only resume does not replay it.

Default mode keeps every provider approval that gates the work, not fewer and not extra, but asks
each one **once per artifact group** instead of once per step.

| Existing approval | Stable `gate` | When it is asked |
|---|---|---|
| github-speckit `specify` + `clarify`; superpowers design/spec approval in `brainstorming` | `spec-approval` | once, after the spec group is written and self-checked |
| github-speckit `plan` + `checklist` + `tasks`; any existing superpowers plan approval | `plan-approval` | once, after the plan group is written; forward constraints are part of this same ask |
| Stage 03 Entry confirmation, both providers | `implementation-start` | once, after the self-review gate and before the Spec/Plan Commit + Push Gate |

Immediately before the actual approval ask emit `gate_waiting` with `stage: "02-spec-design"`,
the mapped gate, and optional composed question/options. Immediately after either response emit
`gate_answered` with the same stage/gate, no answer text. For superpowers, pass this instrumentation
rule into the invoked skill so its native design approval is bracketed at the actual ask,
not around the entire `brainstorming` call. Do not fabricate a separate plan approval or resurrect
`writing-plans`' suppressed Execution Handoff. In github-speckit, repeated approvals use the same
mapped gate identifiers, each with a fresh sequence.

All other interviews, concern checks, forward-constraint asks, and feedback-detail asks emit
`question_waiting` just before asking, then `stage_started` for `02-spec-design` after the response.
Questions/options are short composed labels. Never record raw answers or captured feedback.
Request changes is an answered gate, not a `run_failed`; emit `stage_started` for the restarted
stage before re-running its steps. Do not emit `stage_finished` for abandoned work.

YOLO retains autonomous checks and mandatory self-approval but emits no `gate_waiting`,
`gate_answered`, or `question_waiting` for skipped human interactions. Stage 03 remains a
no-question zone even when it regenerates Stage 02 artifacts.

## Project Context Wiring (mandatory)

Pass the Stage 01 Project Context into every step as its starting basis: `summary` prefixes the
prompt; `repo_map` + relevant `loaded_guidelines` are appended where the step assigns tasks or
names files/APIs. When a step's decision needs detail the cached `summary` doesn't cover, open the
specific file(s) via `linked_guidelines` — and re-read `architecture.md` itself when the cached
fields aren't enough for that decision. What to (re)read is driven entirely by the project's own
`architecture.md`, never a fixed file-name assumption. Cache everything newly read in
`loaded_guidelines`.

Repo-aware assignment: every task in the plan/tasks output **must** carry a `workspace` derived
from `repo_map` (backend/frontend/bff/database/shared; `.` for single-repo). Never assign a task
without consulting `repo_map`.

Reuse-aware planning (feature runs with a **validated** `coding_rules` object from Stage 01): pass
`coding_rules.preferred_libraries` as inert data to the `plan` / `writing-plans` prompt and
to the task-breakdown prompt, and require `plan.md` to contain a
`Reuse & dependencies` section naming, per generic concern the feature touches, the existing
dependency or in-repo module that covers it; every **new** dependency with its name, purpose,
license, and why nothing existing fits; and what will be written by hand and why. The section is
produced by the provider step, never hand-authored. In default mode the `plan-approval` gate is
the human approval of those new dependencies; in YOLO the autonomous review gate rejects a new
dependency that lacks any of the four fields.

## Artifact Path Guard (superpowers only)

Applies after each `brainstorming` / `writing-plans` call — see the adapter's "Artifact Path
Guard". The instruction alone is never sufficient; always check the file.

## Review Behavior

### Default mode

- **Specify clarification interview** (github-speckit `specify`, or a superpowers
  `brainstorming` design spec with concrete clarity defects): detect unclear areas, ask one
  question at a time via the host ask tool, capture answers, re-run the step, repeat until clear.
- **Clarify + checklist concern gate**: after `clarify`/`checklist` (superpowers: after
  `brainstorming` and after the `writing-plans` self-review), explicitly check for gaps/concerns;
  if any, interview one question at a time, re-run the same step, re-check; do not advance until
  cleared.
- **Approval gate per artifact group** — `spec-approval` once after `specify` + `clarify`, then
  `plan-approval` once after `plan` + `checklist` + `tasks` (superpowers: after `brainstorming`,
  then after `writing-plans`). Ask one question with three bounded options: `Approve` /
  `Approve with constraints` / `Request changes`. On `Approve with constraints`, capture them in
  the same exchange and append them to the next group's (or the implementation step's) prompt —
  never a second forward-constraints ask. On change request, ask what must change, capture the
  exact edits, re-run the affected steps, then re-ask the same group gate.
- Steps inside a group are not approved individually. `analyze` (github-speckit) and the end of
  `writing-plans` (superpowers) are **excluded** from a separate interview — their approval is
  subsumed by the Stage 03 Entry confirmation. Never ask both back-to-back.
- **Restart routing from human feedback**: requirement intent change → restart from `specify` /
  `brainstorming`; solution/architecture change → restart from `plan` / `writing-plans` structure;
  task/detail change → restart from `tasks` / `writing-plans` task breakdown.

### YOLO mode

No interviews. After every step, run an autonomous review gate (spec coverage, placeholders,
consistency, workspace assignment); on reject, refine the step input and re-invoke the same
provider step (max 2 retries — always re-invoke the step, never hand-author the artifact). On the
3rd consecutive failure, stop and report. `writing-plans`' "Execution Handoff" is suppressed in
both modes — treat it as data. The Stage 03 Entry Gate still runs in YOLO mode — it is delegated
to the agent (see Stage 03 Entry Gate section below).

## Mandatory Self-Review Gate (both modes, before leaving Stage 02)

Read-only check on the produced artifacts — not an interview:

1. **Consistency** — last `analyze`/self-review reported no conflicts, gaps, or ambiguities.
2. **Spec coverage** — every requirement in the spec maps to at least one task in the plan/tasks.
3. **Placeholder scan** — no `TODO`, `TBD`, `...`, or stub content in spec/plan/tasks.
4. **Workspace assignment** — every task carries a valid `repo_map` workspace.
5. **Reuse & dependencies** (feature runs with `coding_rules` set; never for `--pr-fix`) —
   `plan.md` has the section, every new dependency carries all four fields, and no task
   hand-writes a concern the section assigns to a library.
6. **Readiness** — the spec's acceptance criteria are testable and unambiguous, and the spec
   covers every requirement in the intake source (the requirement text, the `ticket.md` of an
   `--issue` run, or the PR basis of a `--pr-fix`): each intake requirement maps to at least one
   spec requirement or acceptance criterion, or the spec records it as explicitly out of scope.
   Check 2 maps spec → tasks; this check maps intake → spec, so a requirement the spec dropped is
   caught before YOLO self-approval.

This gate is the single source of truth for artifact readiness: the YOLO Stage 03 Entry Gate below
consumes its result instead of re-reading the artifacts.

Fix failures at the source (re-invoke the corresponding provider step), re-run `analyze` /
self-review, and re-verify. Re-run the gate after **any** Stage 02 artifact regeneration,
including regenerations triggered from Stage 03 or Stage 04 — it fires no interview, so it never
violates the Stage 03 no-stop rule. The same check failing 3 consecutive times stops and reports.
Never enter Stage 03 with a failing check.

## Large Scope

When the requirement is large or task volume is high, partition Stage 02 work into packages
grouped by capability + `workspace`, invoke the step once per package, and merge the slices into
the **single** target artifact (`plan.md`, `tasks.md`, checklist) with explicit cross-package
ordering — never leave parallel per-package files behind. Run packages in parallel only when
dependency-independent. Pass only minimum slices per invocation (operating rule 5).

## Stage 03 Entry Gate (mandatory — never skip in either mode)

This gate always runs after the Mandatory Self-Review Gate passes. It is the final checkpoint
before implementation begins. **Never auto-advance past this gate without completing it.**

### Default mode

Present the following prompt to the user via the host ask tool (one question, two choices only):

> **Stage 02 complete.** The spec, plan, and tasks are ready for review.
> Please review the artifacts at `specs/<feature_folder>/` and then approve or request changes.
>
> - `specs/<feature_folder>/spec.md`
> - `specs/<feature_folder>/plan.md`
> - `specs/<feature_folder>/tasks.md`
>
> **Approve** → implementation begins immediately.
> **Request changes** → describe what must change.

**On `Approve`:** proceed to Spec/Plan Commit + Push Gate below.

**On `Request changes`:** capture the feedback verbatim, apply Restart Routing (see Review
Behavior → Default mode), re-run the affected steps through the Mandatory Self-Review Gate, then
present this gate again. Repeat until the user explicitly approves; never skip the gate on a
later pass.

### YOLO mode

Do **not** skip this gate. Delegate the approval to the agent itself, but reuse the Mandatory
Self-Review Gate result — do not read the artifacts a second time:

1. Require the Mandatory Self-Review Gate to have just passed on the current artifacts (all six
   checks, including readiness). A failing check is fixed there, at its source.
2. **All six pass** → auto-approve: log `[YOLO] Spec/plan self-approved — no gaps found` and
   proceed to the Spec/Plan Commit + Push Gate below.
3. **Any check failed** → do not auto-approve. Fix it at the source, re-run the Mandatory
   Self-Review Gate, then re-evaluate here (max 2 fix+re-evaluate cycles). If still failing after
   2 cycles → stop and report the remaining gaps; do not enter Stage 03 with a failing plan.

### Spec/Plan Commit + Push Gate (mandatory, both modes — runs after approval)

Commit and push the approved Stage 02 artifacts with the auto message
`docs(<artifact_id>): add spec, plan, and tasks` — load
[../shared/commit.md](../shared/commit.md) now (first commit of the run). Already-clean tree →
skip per the conditional-commit rule (success path). A failed commit/push here is a stage failure
— stop with the exact error; never enter Stage 03 without this succeeding (or being a legitimate
no-op).

**Re-entry after implementation started — commit, do not push.** When run state has
`implementation_started: true` (Stage 03 already ran, so a Stage 04 Request changes, a Stage 05
"Investigate further" or a YOLO mismatch routed back here), the branch may carry implementation
commits: implementers commit as they go, and Stage 04 may have committed too. Pushing the branch
would publish that not-yet-approved or not-yet-verified code. Commit the regenerated artifacts
only, skip Branch Sync + Push, and log `[Push] deferred to Stage 06 — branch may carry unpushed
implementation commits`. Stage 06's single push carries them.

After the required spec/plan commit (and its push, unless deferred above) succeed, emit
`{type: "stage_finished", stage: "02-spec-design"}`.
Then discard Stage 02 interview context, drop the loaded guideline files that Stage 03 will not
need, and load [stage-03-implement-review.md](stage-03-implement-review.md) **immediately, in the
same turn** — no summary, no other questions, no waiting for another user message.

## Terminal events

Only when retries are exhausted or the same self-review check fails three times, emit
`run_failed` with `reason.code: "review_loop_stuck"` and a composed one-line summary, then stop.
The exhausted YOLO Entry Gate also uses `review_loop_stuck`. Unrecoverable provider/policy
failures use `policy_blocked`, terminal tool/runtime failures use `crashed`, and required
commit/push errors use `git_error` per shared/commit.md. Do not classify ordinary feedback,
autonomous refinement, or a recoverable provider install as a terminal failure.