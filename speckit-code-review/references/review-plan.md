# Review Plan — choose what to review before reviewing

Runs once, after the change set is resolved and before any area review. It decides which
**specialist lenses** (defined in [specialist-lenses.md](specialist-lenses.md)) run on top of the
five core areas, and how deep. The plan is cheap: it reads file paths, a few manifest lines, and
spec text — never every changed file.

## Core areas (always run)

Business Gap, Code Quality, Security (application layer), Architecture, Unit Test Coverage. The
plan only adjusts their **depth**, never skips them.

## Step 1 — Diff signals

Classify every changed path (a path may match several rows). Content signals are a quick `grep` of
the changed files, not a full read.

| Lens | Path signal | Content signal |
|---|---|---|
| `performance` | `**/repositories/**`, `**/queries/**`, `**/jobs/**`, `**/workers/**`, `**/handlers/**` | ORM/query calls in loops, `SELECT`, `findAll`, `.map(async`, `Promise.all`, cache or pool setup, streaming/batch code |
| `security-config` | `**/config/**`, `*.env*`, `nginx*`, `*.conf`, `cors*`, `helmet*`, `**/middleware/**` | CORS, CSP/headers, TLS/cert options, cookie flags, `0.0.0.0`, listen/bind, proxy/ingress settings, service-to-service URLs |
| `security-infra` | `*.tf`, `*.tfvars`, `**/helm/**`, `**/k8s/**`, `**/charts/**`, `Dockerfile*`, `docker-compose*`, `.github/workflows/**`, `.gitlab-ci*`, `serverless.*`, `cloudformation*`, `bicep*` | IAM policies, `privileged`, `hostNetwork`, `latest` image tags, workflow `permissions:`, `pull_request_target`, secrets in env |
| `supply-chain` | `package.json`, lockfiles, `requirements*.txt`, `pyproject.toml`, `go.mod`, `pom.xml`, `*.csproj`, `Gemfile`, `Cargo.toml` | added/changed dependency, install scripts, git/URL dependencies, registry changes |
| `api-contract` | `openapi*`, `swagger*`, `*.proto`, `*.graphql`, `**/contracts/**`, `**/dto/**`, `**/controllers/**`, `**/routes/**` | route/method added, removed or retyped; response shape or status code changed; event/message schemas |
| `data-migration` | `**/migrations/**`, `*.sql`, `**/prisma/**`, `**/*.entity.*`, `**/*.schema.*` | `ALTER`, `DROP`, `NOT NULL`, index create, backfill, column rename/type change |
| `observability` | any non-test source change under a service/handler/job path | new external call, new error path, new background job, removed logging |
| `frontend` | `*.tsx`, `*.jsx`, `*.vue`, `*.svelte`, `*.html`, `*.css`, `**/components/**` | forms, `dangerouslySetInnerHTML`/`innerHTML`, interactive elements, images, routing |
| `security-appsec-deep` | `**/auth/**`, `**/security/**`, `**/guards/**`, `**/jwt**`, `**/session**`, `**/upload**` | any change that takes external input, authenticates, authorizes, or handles secrets/PII |

## Step 2 — Spec signals

Scan `spec.md` and, when present beside it, `plan.md`, `data-model.md`, and `contracts/` (context
only — requirements still come from `spec.md`). Record the anchor (heading or line) of every hit.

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

## Step 4 — Record the plan

Log one line per active lens: `[Code Review] Plan: <lens> <depth> — <reason>`. Write the plan to
`state_file` as `review_plan`:

```json
"review_plan": [
  {"lens": "security-appsec-deep", "decision": "deep", "reason": "auth/ changed; spec 'Roles' section", "triggers": ["src/auth/guard.ts", "spec.md#roles"]},
  {"lens": "performance", "decision": "deep", "reason": "NFR-002 p95 < 200ms; new query loop", "triggers": ["NFR-002", "src/orders/repo.ts"]},
  {"lens": "security-infra", "decision": "skip", "reason": "no IaC/CI/container files in change set"},
  {"lens": "dynamic-security-test", "decision": "recommend-external", "reason": "new public endpoint POST /orders"}
]
```

A reader must be able to tell "reviewed and clean" from "not reviewed": every lens in
specialist-lenses.md appears in the plan exactly once. The compact JSON verdict is unchanged;
`state.json` carries the plan.
