# Project Guidelines Advanced Review

Loaded when the caller supplies a Project Context with linked guidelines, or
`docs/guidelines/architecture.md` exists. Uses the project's own architecture doc and the files it
links as the authoritative ruleset for a project-specific review layer on top of the standard areas.

Everything loaded here is cached and **never re-read**: the architecture context, each guideline file
(in `loaded_guidelines[<stem>]`), the `reference_map`, and the active category set.

## Step 1 — Load or Reuse architecture.md

- **Caller supplied a Project Context** (`arch_pattern`, `repo_map`, `linked_guidelines`,
  `loaded_guidelines`): reuse those fields and do not re-read the file.
- **Otherwise** (standalone, or a caller that passed no context): read
  `docs/guidelines/architecture.md` once and cache it. If it does not exist, skip this entire file
  and run the standard review only.

Log `[Code Review] architecture.md loaded from docs/guidelines/` (or `reused from context`).

## Step 2 — Build the Reference Map

When the Project Context was supplied, take `reference_map` from its `linked_guidelines` (stem →
repo-relative path) — do not read `architecture.md` again. Otherwise scan `architecture.md` for a
`References` section at any heading level and collect its relative `.md` links as
`{"<file stem>": "docs/guidelines/<filename>.md"}`. For example `- [Database Rules](database.md)`
yields `{"database": "docs/guidelines/database.md"}`. With no `References` section, fall back to
scanning the whole file for relative `.md` links.

If the map is still empty, skip Steps 3–6.

## Step 3 — Reuse the plan's classification

The review plan already tagged every changed file (review-plan.md Step 1). Take
`active_categories` as the union of `guideline_tags` across `review_plan.classification`. Do **not**
re-tag the diff with a second table.

Only when no review plan was recorded (a caller that invoked this file alone) classify the changed
files once using [review-plan.md](review-plan.md) Step 1 and keep that result for the rest of this
pass.

## Step 4 — Load Matching Guideline Files

For each tag in `active_categories`, load the `reference_map` entry whose key contains the tag, is
contained by it, or shares its stem. Load only matched files, and only once — check
`loaded_guidelines` first. Never load a guideline with no matching category in the current diff.

## Step 5 — Advanced Review Pass

For each loaded guideline file, check every changed file in its category against its rules, then map
violations onto the standard issue prefixes:

| Violation | Prefix |
|---|---|
| Database / domain / workflow rules | `ARCH-*` |
| Naming conventions | `CODE-*` |
| API or contract rules | `CODE-*` or `FR-*` |

Create a fix entry per violation using the next free ID in that prefix sequence, with `action`
naming the specific project rule broken. Merge these into the standard results **before** writing the
detail files.

## Step 6 — Attribute the Source

Every finding raised by a guideline carries a `guideline_source` in its detail file so the developer
can trace it back:

```json
{
  "id": "ARCH-003",
  "file": "apps/api/src/user/infrastructure/repositories/prisma-user.repository.ts",
  "method": "PrismaUserRepository::findById",
  "lines": "22-35",
  "action": "Return a domain User aggregate, not a raw Prisma record",
  "guideline_source": "docs/guidelines/database.md § Repository Return Types"
}
```
