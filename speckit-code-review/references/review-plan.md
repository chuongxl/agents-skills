# Review Plan — choose what to review before reviewing

Runs once, after the change set is resolved and before any area review. One pass produces the
**single path classification** every later step reuses (guideline categories and specialist
lenses), then decides which lenses run on top of the core areas and how deep. The plan is cheap: it
reads file paths, a few manifest lines, and spec text — never every changed file.

## Core areas (always run)

Business Gap, Code Quality, Security (application layer), Architecture, Unit Test Coverage. The
plan only adjusts their **depth**, never skips them. Git hook checks are **not** a core area — they
are run by [git-hook-checks.md](git-hook-checks.md) unless the `caller_gates` input contains
`"git-hooks"`, in which case the caller's commit/push gate (`speckit-auto` R2c) owns them.

## Step 1 — Classify the change set once

Classify every changed path (a path may match several rows). Content signals are a quick `grep` of
the changed files, not a full read. Record the result as `classification`: `path` →
`{lenses[], guideline_tags[]}`. Later steps — including
[project-guidelines-review.md](project-guidelines-review.md) — read this map and must not re-tag the
diff.

| Path signal | Content signal | Lenses | Guideline tag |
|---|---|---|---|
| `**/repositories/**`, `**/queries/**`, `**/jobs/**`, `**/workers/**`, `**/handlers/**` | ORM/query calls in loops, `SELECT`, `findAll`, `.map(async`, `Promise.all`, cache or pool setup, streaming/batch code | `performance`, `observability` | `database` |
| `**/migrations/**`, `*.sql`, `**/prisma/**`, `**/*.entity.*`, `**/*.schema.*` | `ALTER`, `DROP`, `NOT NULL`, index create, backfill, column rename/type change | `data-migration` | `database` |
| `**/domain/**`, `**/aggregates/**`, `**/entities/**`, `**/value-objects/**` | invariants, aggregate boundaries | — (Architecture core) | `domain` |
| `**/workflow**`, `**/saga**`, `**/state-machine**`, `**/process**` | state transitions, orchestration | — (Architecture core) | `workflow` |
| `openapi*`, `swagger*`, `*.proto`, `*.graphql`, `**/contracts/**`, `**/dto/**`, `**/controllers/**`, `**/presentation/**`, `**/routes/**` | route/method added, removed or retyped; response shape or status code changed; event/message schemas | `api-contract` | `api` |
| `**/auth/**`, `**/security/**`, `**/guards/**`, `**/jwt**`, `**/session**`, `**/upload**` | any change that takes external input, authenticates, authorizes, or handles secrets/PII | `security-appsec-deep` | `security` |
| `**/config/**`, `**/env/**`, `*.env*`, `nginx*`, `*.conf`, `cors*`, `helmet*`, `**/middleware/**` | CORS, CSP/headers, TLS/cert options, cookie flags, `0.0.0.0`, listen/bind, proxy/ingress settings, service-to-service URLs | `security-config` | `config` |
| `*.tf`, `*.tfvars`, `**/helm/**`, `**/k8s/**`, `**/charts/**`, `Dockerfile*`, `docker-compose*`, `.github/workflows/**`, `.gitlab-ci*`, `serverless.*`, `cloudformation*`, `bicep*` | IAM policies, `privileged`, `hostNetwork`, `latest` image tags, workflow `permissions:`, `pull_request_target`, secrets in env | `security-infra` | `config` |
| `package.json`, lockfiles, `requirements*.txt`, `pyproject.toml`, `go.mod`, `pom.xml`, `*.csproj`, `Gemfile`, `Cargo.toml` | added/changed dependency, install scripts, git/URL dependencies, registry changes | `supply-chain` | `config` |
| any non-test source change under a service/handler/job path | new external call, new error path, new background job, removed logging | `observability` | — |
| `*.tsx`, `*.jsx`, `*.vue`, `*.svelte`, `*.html`, `*.css`, `**/components/**` | forms, `dangerouslySetInnerHTML`/`innerHTML`, interactive elements, images, routing | `frontend` | — |
| `**/*.spec.*`, `**/*.test.*`, `**/tests/**` | tests only | — | `testing` |

## Step 2 — Spec signals

This step is the **only writer** of `spec_context.signals` (SKILL.md procedure step 1 records the
fingerprint and checklist only). Reuse those signals when their `fingerprint` matches the current
`spec_fingerprint` (SKILL.md Procedure step 1) — do not rescan the spec. Otherwise scan `spec.md`
and, when present beside it, `plan.md`, `data-model.md` and `contracts/` (context only —
requirements still come from `spec.md`), and record the anchor (heading or line) of every hit as
`{lens, anchor}` in `spec_context.signals`.

| Lens | Spec signal |
|---|---|
| `performance` | latency/p95/p99, throughput, rps, "scale", "concurrent", pagination, cache, SLA, large volumes |
| `security-config`, `security-infra` | TLS, encryption, network, firewall, VPC, ingress, IAM, least privilege, secrets, deployment |
| `security-appsec-deep` | auth, roles, permissions, tenant, PII, payment, token, session, audit, OWASP |
| `supply-chain` | licence, SBOM, vendor, third-party, new library |
| `api-contract` | API, endpoint, contract, versioning, backward compatible, webhook, event schema |
| `data-migration` | migration, backfill, schema, retention, rollback, zero-downtime |
| `observability` | logging, metrics, tracing, alert, SLO, monitoring, runbook |
| `frontend` | UI, accessibility, WCAG, responsive, i18n, form |

## Step 3 — Decide

For every lens produce one decision:

- `deep` — a diff signal **and** a spec signal, or a diff signal on a high-risk path
  (`security-appsec-deep`, `security-infra`, `data-migration`, `api-contract` with a removed or
  retyped field).
- `light` — a diff signal only. Apply the lens's first-pass checks only.
- `skip` — no signal. Record why, e.g. `no IaC files in change set`.
- `recommend-external` — a check this skill cannot do statically (DAST, load/soak test, penetration
  test, accessibility scan in a browser, license audit). Emit it as a plan note when the matching
  lens is `deep` or the spec asks for it. It is **never** a finding, never in `fixes`, and never
  blocks a pass.

Guardrails:

- A spec signal alone (no changed file) is `skip` with the reason, unless the spec requirement is
  itself unimplemented — that is already a Business Gap finding.
- Unknown file types default to Code Quality only. Do not invent a lens for them.
- A requirement that names a concrete number or standard (`p95 < 200ms`, `WCAG AA`, `TLS 1.2+`)
  forces its lens to at least `light` and becomes an explicit check against that number.

## Step 4 — Run the active lenses

Run only the lenses marked `light` or `deep`. `light` = the **First pass** items only; `deep` =
First pass plus **Deep**. Lens findings reuse the existing prefixes and detail files so callers need
no change — the prefix says how the fix is routed (`ARCH-*` regenerates the plan,
`SEC-*`/`CODE-*` are fixed directly):

| Lens | Prefix | Detail file |
|---|---|---|
| `performance` | `CODE-*` (spec NFR violated → `NFR-*`) | `code-quality.json` |
| `security-appsec-deep` | `SEC-*` | `security.json` |
| `security-config` | `SEC-*` | `security.json` |
| `security-infra` | `SEC-*` | `security.json` |
| `supply-chain` | `SEC-*` (undeclared new dependency stays `ARCH-*` per reuse-dependencies.md) | `security.json` |
| `api-contract` | `ARCH-*` (spec contradiction → `FR-*`) | `architecture.json` |
| `data-migration` | `ARCH-*` | `architecture.json` |
| `observability` | `CODE-*` (spec NFR violated → `NFR-*`) | `code-quality.json` |
| `frontend` | `CODE-*` (spec NFR violated → `NFR-*`) | `code-quality.json` |

Every finding carries `lens` in its detail-file entry. Security findings also carry `cwe` or an
OWASP category (Top 10, API Top 10, or ASVS item) when one clearly applies.

**Evidence rule.** Every finding blocks a pass, so report only what the changed code or config
demonstrates, citing `file` and `lines`. A concern you cannot confirm from the change set (runtime
behaviour, deployed config, data volume) goes in the plan as `recommend-external`, not as a finding.

**Ownership rule.** A lens extends the core area that owns its prefix; it never restates a core
checklist item. When two areas could raise the same issue, only the owning area reports it and the
other merges its evidence into that finding.

### performance

First pass: N+1 or per-item queries in loops; unbounded reads (`findAll`, no pagination or limit);
sync/blocking I/O on request paths; missing timeouts on outbound calls; work repeated inside loops
that could be hoisted. Deep: missing index for a new filter/sort/join column; query shape vs. table
size in the spec; cache without invalidation or TTL; unbounded in-memory collections or streams read
whole; lock scope and transaction length; concurrency limits and backpressure on queues/workers;
check the code against each numeric NFR in the spec.

### security-appsec-deep

Extends the core Security checklist with data-flow reasoning. Trace each external input (request,
message, file, env) to its sinks and each protected resource back to its authorization check. First
pass: authz on every new route/handler, ownership checks on ID-addressed resources, input validation
at the boundary. Deep: tenant isolation in every query, mass assignment, token
lifetime/rotation/revocation vs. spec, secrets and PII in logs/errors/responses, rate limiting on
auth and expensive endpoints, audit events for sensitive actions, abuse cases the spec implies.

### security-config

First pass: CORS origins, security headers/CSP, cookie flags, TLS version and verification disabled,
debug/verbose errors, default credentials, services bound to `0.0.0.0` without need. Deep: trust of
proxy headers, service-to-service auth (mTLS/tokens), egress to arbitrary hosts (SSRF surface),
config that differs per environment without a safe default, secrets sourced from code or committed
env files.

### security-infra

First pass: wildcard IAM actions/resources, public buckets/ports/ingress, containers running as root
or privileged, unpinned (`latest`) base images and actions, secrets in Dockerfiles, CI, or workflow
env, workflow `permissions:` broader than needed, `pull_request_target` with untrusted checkout.
Deep: unencrypted storage/volumes/queues, missing network policies or security groups scoped too
wide, no resource limits, missing backup/retention for data stores, third-party actions not pinned
to a commit.

### supply-chain

First pass: new or upgraded dependency declared without a matching lockfile change (and vice versa),
install/postinstall scripts, git/URL/tarball dependencies, registry or index overrides, packages
that look like typosquats of declared ones. Deep: licence incompatible with a licence stated in the
spec or repo; abandoned or deprecated package; heavy transitive growth for a trivial need.
Known-CVE lookups need a scanner: plan it as `recommend-external` unless one is installed and
configured.

### api-contract

First pass: route, method, status code, field name/type/nullability, enum, or error-shape changes;
removed or renamed fields; new required request fields; changed pagination or auth requirements. A
breaking change with no version bump or spec approval is `high`. Deep: contract file
(OpenAPI/proto/GraphQL) out of sync with code; idempotency of retried operations; event/message
schema compatibility for existing consumers; consistency with `contracts/` and `plan.md` when
present.

### data-migration

First pass: destructive statements (`DROP`, column type narrowing, `NOT NULL` without default or
backfill); a migration with no rollback or no safe re-run; schema change not matched by code, or
code not matched by schema; index creation on a large table without a non-blocking form. Deep: code
deployed before/after migration compatibility (expand/contract ordering), long locks, backfill
batching and resumability, data retention or deletion rules from the spec.

### observability

First pass: new external call, background job, or error path with no log or metric; swallowed
errors; logging of secrets/PII; removed existing logs or metrics. Deep: correlation/trace
propagation across the new call; metric names and labels following the project convention; alerts
or runbook notes where the spec states an SLO.

### frontend

First pass: unescaped HTML injection (`innerHTML`, `dangerouslySetInnerHTML`), form controls without
labels, images without alt text, click handlers on non-interactive elements, missing
loading/error/empty states, secrets or tokens in client bundles. Deep: keyboard and focus handling,
ARIA misuse, contrast or WCAG level stated in the spec, re-render or bundle-size regressions on hot
screens, i18n of new strings when the project uses it.

## Step 5 — Record the plan

Log one line per active lens: `[Code Review] Plan: <lens> <depth> — <reason>`. Write the plan and
the classification to `state_file` as `review_plan`:

```json
"review_plan": {
  "change_paths": ["src/auth/guard.ts", "src/orders/repo.ts"],
  "content_hashes": {"src/auth/guard.ts": "3b18e512dba79e4c8300dd08aeb37f8e728b8dad", "src/orders/repo.ts": "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"},
  "classification": {"src/auth/guard.ts": {"lenses": ["security-appsec-deep"], "guideline_tags": ["security"]}},
  "lenses": [
    {"lens": "security-appsec-deep", "decision": "deep", "reason": "auth/ changed; spec 'Roles' section", "triggers": ["src/auth/guard.ts", "spec.md#roles"]},
    {"lens": "performance", "decision": "deep", "reason": "NFR-002 p95 < 200ms; new query loop", "triggers": ["NFR-002", "src/orders/repo.ts"]},
    {"lens": "security-infra", "decision": "skip", "reason": "no IaC/CI/container files in change set"},
    {"lens": "dynamic-security-test", "decision": "recommend-external", "reason": "new public endpoint POST /orders"}
  ]
}
```

A reader must be able to tell "reviewed and clean" from "not reviewed": every lens above appears in
the plan exactly once. The compact JSON verdict is unchanged; `state.json` carries the plan.

`content_hashes` maps every path in `change_paths` to `git hash-object -- <path>` of the content
this plan classified (`deleted` for a removed path).

**Replanning across iterations.** A fix loop usually re-invokes this skill on the same feature.
When SKILL.md step 3 finds an unchanged plan (`change_paths` unchanged as a set **and**
`spec_context.fingerprint` equal to the current `spec_fingerprint`), it reuses the recorded plan
and classification and does not re-run Steps 2–3 (log `[Code Review] Plan: reused`). Recompute the
whole plan when the path set **or** the spec/context fingerprint changed: a spec edit that adds or
tightens a numeric NFR must be able to change a lens's depth.

**Incremental re-check.** A reused plan is still checked against content, because a fix usually
edits paths that are already in the set. For each path whose current hash differs from
`content_hashes[path]`, run the Step 1 content-signal grep on that path only:

- A hit for a lens the path did not carry adds it to that path's `classification` entry (and its
  guideline tag, if any).
- A lens that was `skip` becomes at least `light`, with `reason` naming the path and the signal; a
  hit that meets a Step 3 `deep` rule raises it to `deep`.
- A decision is never lowered on reuse, even when a signal disappeared — only a full recompute can
  lower it.
- A path that is now `deleted` has nothing to grep: only its hash is updated.
- Update `content_hashes[path]`, then log `[Code Review] Plan: re-checked <n> changed path(s)`.

Then run Step 4 for every lens marked `light` or `deep`.
