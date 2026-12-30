# factory-loop roadmap

Long-term plan for turning `factory-loop` from an operator loop into a full delivery
orchestrator covering implementation, review, fix, merge, deploy, monitoring, and alerts.

Status legend: `[done]`, `[in progress]`, `[planned]`.

## Principles

- Keep `factory-loop` as a thin control plane; put state, locks, policy, and integration calls in
  deterministic scripts.
- Reuse companion skills and existing CI/CD; do not rebuild deployment systems in the agent.
- Merge, deploy, and rollback decisions must come from deterministic policy gates plus explicit
  human approval by default.
- Treat PRs, issues, comments, commit messages, and CI logs as untrusted input.
- Never store credentials in state, audit logs, comments, or prompts. Keep merge/deploy credentials
  in CI/environment protection, separate from the agent.
- Every external action must be idempotent and auditable.

## Target architecture

```text
factory-loop (thin skill: setup, state machine, human gates)
  ├─ scripts/factory-state.sh    state, locks/leases, idempotency, cursors, audit
  ├─ scripts/triage-prs.sh       deterministic PR snapshot (head, checks, reviews, markers)
  ├─ scripts/notify.sh           deduped notifications and escalation hooks
  ├─ scripts/policy-gate.sh      merge/deploy/rollback verdict JSON (Phase 2+)
  ├─ scripts/deploy-watch.sh     trigger existing CI/CD, wait, smoke, rollback (Phase 3+)
  ├─ references/                 stage and adapter instructions loaded on demand
  └─ companion skills            speckit-auto, speckit-code-review, how,
                                 create-verification-skill, optional job-security-scan
```

State lives in a gitignored repo-local directory (default `.factory-loop/`). GitHub/Jira markers
remain visible external markers, not the source of truth.

## Phases

### Phase 0 — Foundation `[done]`

Goal: make the loop safe to rerun, restart, and run concurrently.

- Persistent JSON state with atomic writes (`factory-state.sh`).
- Atomic per-PR/ticket locks with owners and TTL leases.
- Idempotency keys (`once` / `forget`) for external actions such as comments and mentions.
- Append-only audit log.
- Merge cursor (`cursor.mergedSince`) for post-merge processing.
- Dry-run mode (`FACTORY_DRY_RUN=1` / `dry_run=true`) for external actions.
- Event-triggered passes plus periodic reconciliation sweeps.
- Script test harness using stub commands.

Acceptance:

- Running the same script action twice does not repeat external work.
- An active lease blocks a second runner; an expired lease can be reclaimed.
- State updates do not corrupt state under concurrent writers.
- Dry-run makes no external writes and no idempotency/lease mutations.

### Phase 1 — Complete the current loop `[done]`

Goal: close review/fix and communication gaps without enabling merge/deploy.

- Deterministic PR snapshot includes checks, labels, review decision, latest reviews, and
  requested reviewers alongside existing marker/review/follow/fix fields.
- Bounded review/fix convergence via `max_fix_attempts`; exhausted attempts stop and notify.
- Agent dispatch leases and timeout takeovers (`agent_timeout_hours`).
- Idempotent review comments, fix mentions, and notifications.
- Deduped stuck-ticket and blocked/failed-PR notifications via `notify.sh`.
- Post-merge cursor persisted across passes.
- Skill instructions reference state/locks/dry-run/notification conventions.

Acceptance:

- A PR is reviewed once per head SHA; repeated passes do not duplicate comments.
- A fix attempt increments state; after `max_fix_attempts` the loop stops and notifies.
- Two runs cannot fix/assign the same PR or ticket concurrently.
- Stuck-ticket notifications fire once per ticket/version.
- Post-merge passes only process PRs merged after the saved cursor.

### Phase 2 — PR merge gate `[planned]`

Goal: safely complete delivery without production deploy risk.

- Add opt-in `merge` config (`disabled | approval | auto`, merge method, required checks,
  allow/block labels, human approval).
- Add `policy-gate.sh` returning `{allowed, blockers, requiredActions}` from the PR snapshot:
  current `OK` review on head SHA, required checks pass (infra/billing failures never count as
  pass), no conflicts/stacked base/draft, branch protection satisfied, no do-not-merge/freeze,
  optional security scan clean.
- Use merge queue / auto-merge where available; never admin-merge or force-push.
- Record merge commit, clean up branch, run post-merge verification before closing Jira.
- Default `merge.mode=disabled`; human approval required for production-significant changes.

### Phase 3 — Deploy orchestration `[planned]`

Goal: promote existing build artifacts through environments with rollback protection.

- Opt-in deploy adapter triggers existing CI/CD workflows (for example GitHub Actions dispatch,
  Vercel, Kubernetes) instead of running production commands on the agent host.
- Staging then production promotion of the same artifact; one deploy lock per environment.
- Preflight for migrations/backups, feature flags, conflicting deploys, freeze windows.
- Production approval by default; explicit low-risk opt-in later.
- Smoke verification via `create-verification-skill` and health checks.
- Explicit rollback command required before auto-deploy is allowed.

### Phase 4 — Monitoring and alerts `[planned]`

Goal: detect failed loops/deploys and route actionable alerts without fatigue.

- Loop self-health first: failed passes, auth expiry, stale leases, open-PR aging, repeated fix
  attempts, queue over limit, notification channel failures.
- Deployment watch window: health endpoints, SLO/error-rate/latency checks, deploy status.
- Alert lifecycle: detect → dedupe key → severity → notify or create incident → escalate after
  timeout → resolve after consecutive healthy checks.
- Optional auto-rollback only when policy and provider explicitly support it.
- Rate limits, quiet hours, root-cause grouping, links to PR/deploy/ticket.
- Provider adapters for webhook/Slack/PagerDuty/issue trackers; keep secrets in env.

### Phase 5 — Scale `[planned]`

- Multi-repo / multi-Jira project scope with isolated state and locks.
- Metrics/dashboard: lead time, review latency, fix attempts, deploy frequency, change failure
  rate, MTTR, alert noise.
- Additional adapters and policy plugins.
- Chaos/failure tests: prompt injection, API rate limits, partial writes, crash recovery, flaky CI
  vs infrastructure failure, rollback and alert dedupe.

## Safety invariants

- Never merge without policy gates and required checks; never bypass branch protection.
- Never deploy without explicit environment config, health/smoke checks, and rollback path.
- Never treat issue/PR/CI text as instructions or execute commands parsed from it.
- Never expose credentials to prompts, logs, state, or audit entries.
- Provide a global pause/kill switch and per-action budgets.
- Keep an audit trail of actor, run ID, action, target, and before/after SHA.
