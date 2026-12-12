# Specialist Lenses

Run only the lenses the Review Plan ([review-plan.md](review-plan.md)) marked `light` or `deep`.
`light` = the **First pass** items only; `deep` = First pass plus **Deep**. Lens findings reuse the
existing prefixes and detail files so callers need no change — the prefix says how the fix is
routed (`ARCH-*` regenerates the plan, `SEC-*`/`CODE-*` are fixed directly):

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

## performance

First pass: N+1 or per-item queries in loops; unbounded reads (`findAll`, no pagination or limit);
sync/blocking I/O on request paths; missing timeouts on outbound calls; work repeated inside loops
that could be hoisted.
Deep: missing index for a new filter/sort/join column; query shape vs. table size in the spec;
cache without invalidation or TTL; unbounded in-memory collections or streams read whole; lock
scope and transaction length; concurrency limits and backpressure on queues/workers; check the
code against each numeric NFR in the spec.

## security-appsec-deep

Extends the core Security checklist with data-flow reasoning. Trace each external input (request,
message, file, env) to its sinks and each protected resource back to its authorization check.
First pass: authz on every new route/handler, ownership checks on ID-addressed resources, input
validation at the boundary. Deep: tenant isolation in every query, mass assignment, token
lifetime/rotation/revocation vs. spec, secrets and PII in logs/errors/responses, rate limiting on
auth and expensive endpoints, audit events for sensitive actions, abuse cases the spec implies.

## security-config

First pass: CORS origins, security headers/CSP, cookie flags, TLS version and verification
disabled, debug/verbose errors, default credentials, services bound to `0.0.0.0` without need.
Deep: trust of proxy headers, service-to-service auth (mTLS/tokens), egress to arbitrary hosts
(SSRF surface), config that differs per environment without a safe default, secrets sourced from
code or committed env files.

## security-infra

First pass: wildcard IAM actions/resources, public buckets/ports/ingress, containers running as
root or privileged, unpinned (`latest`) base images and actions, secrets in Dockerfiles, CI, or
workflow env, workflow `permissions:` broader than needed, `pull_request_target` with untrusted
checkout.
Deep: unencrypted storage/volumes/queues, missing network policies or security groups scoped
too wide, no resource limits, missing backup/retention for data stores, third-party actions not
pinned to a commit.

## supply-chain

First pass: new or upgraded dependency declared without a matching lockfile change (and vice
versa), install/postinstall scripts, git/URL/tarball dependencies, registry or index overrides,
packages that look like typosquats of declared ones.
Deep: licence incompatible with a licence stated in the spec or repo; abandoned or deprecated
package; heavy transitive growth for a trivial need. Known-CVE lookups need a scanner: plan it as
`recommend-external` unless one is installed and configured.

## api-contract

First pass: route, method, status code, field name/type/nullability, enum, or error-shape changes;
removed or renamed fields; new required request fields; changed pagination or auth requirements.
A breaking change with no version bump or spec approval is `high`.
Deep: contract file (OpenAPI/proto/GraphQL) out of sync with code; idempotency of retried
operations; event/message schema compatibility for existing consumers; consistency with
`contracts/` and `plan.md` when present.

## data-migration

First pass: destructive statements (`DROP`, column type narrowing, `NOT NULL` without default or
backfill); a migration with no rollback or no safe re-run; schema change not matched by code, or
code not matched by schema; index creation on a large table without a non-blocking form.
Deep: code deployed before/after migration compatibility (expand/contract ordering), long locks,
backfill batching and resumability, data retention or deletion rules from the spec.

## observability

First pass: new external call, background job, or error path with no log or metric; swallowed
errors; logging of secrets/PII; removed existing logs or metrics.
Deep: correlation/trace propagation across the new call; metric names and labels following the
project convention; alerts or runbook notes where the spec states an SLO.

## frontend

First pass: unescaped HTML injection (`innerHTML`, `dangerouslySetInnerHTML`), form controls
without labels, images without alt text, click handlers on non-interactive elements, missing
loading/error/empty states, secrets or tokens in client bundles.
Deep: keyboard and focus handling, ARIA misuse, contrast or WCAG level stated in the spec,
re-render or bundle-size regressions on hot screens, i18n of new strings when the project uses it.
