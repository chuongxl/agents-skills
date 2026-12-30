# factory-loop test cases

Manual and scripted test cases for `factory-loop`. Live results for the `chuongxl/agent-demo`
run are recorded in [e2e-results.md](e2e-results.md).

## Setup, auth and mode

| ID | Scenario | Preconditions | Steps | Expected result |
|---|---|---|---|---|
| FL-S01 | Missing setup inputs | Skill invoked with no `repo` or `jira_project` | Start the skill | Asks for the GitHub `owner/name`, Jira project key, and `agentops-client` list before any write |
| FL-S02 | GitHub auth valid | `gh auth status` succeeds for the account with repo access | Run setup | Verifies with `gh repo view <repo> --json nameWithOwner,defaultBranchRef`; proceeds without asking for a token |
| FL-S03 | GitHub auth missing | `gh auth status` fails and no token env is set | Run setup | Asks user to run `gh auth login` or export `GH_TOKEN`/`GITHUB_TOKEN`; never asks to paste a token in chat, echo it, or persist it; does not start the loop |
| FL-S04 | Jira MCP missing or unauthorized | No Jira MCP tools or project read fails | Run setup | Asks user to connect/authenticate Jira MCP; stops before Jira passes; never reads Jira credentials from `.env` |
| FL-S05 | Companion skills check | One of `speckit-auto`, `speckit-code-review`, `how`, `create-verification-skill` is missing | Run setup | Names the missing companion skill and asks the user to install it before continuing |
| FL-S06 | Stack detection | Target repo is agent-demo (Next.js/npm/Docker) | Run setup | Reads `AGENTS.md`/`README.md`/CI/package manifest and records the repo's own commands; no hardcoded package-manager command is assumed |
| FL-S07 | Agent mode | User supplies `agentops-client` names | Run setup | Records agent mode and uses those names for ticket assignment and PR-fix mentions |
| FL-S08 | Self mode | User supplies no `agentops-client` names | Run setup | Records self mode: skips agent assignment/mentions and implements tickets and PR fixes itself |
| FL-S09 | First-pass confirmation | All setup checks pass | Reach the confirmation step | Restates inputs, mode, and five tasks; waits for user go; later passes start without re-confirmation |
| FL-S10 | Never merge / write verification | Any pass with an actionable write | Observe all passes | No `gh pr merge`; comments/labels/transitions/pushes preceded by reads; at most 5 PR reviews per pass unless approved |
| FL-S11 | State initialization | Valid repo/project | Run setup | `scripts/factory-state.sh init` creates gitignored `.factory-loop/state.json`; rerun with same repo/project succeeds; different repo/project is rejected |
| FL-S12 | Dry-run setup | `dry_run=true` or `FACTORY_DRY_RUN=1` | Run setup and one pass | No comments, mentions, labels, transitions, pushes, state mutations, or idempotency/lease writes; report says what would happen |

## Triage script

| ID | Scenario | Preconditions | Steps | Expected result |
|---|---|---|---|---|
| FL-T01 | Missing repo argument | Run `triage-prs.sh` with no argument | Execute script | Exits 2 with usage message mentioning `owner/repo` and optional marker regex; no `gh` call |
| FL-T02 | Live agent-demo output shape | `gh` authenticated for `chuongxl/agent-demo` | Run `triage-prs.sh chuongxl/agent-demo` | One valid JSON line per open PR (currently 6); each has `pr`, `head`, `review`, `follow`, `fixMention`; stdout is valid JSON lines |
| FL-T03 | OK verdict | Latest marker review says `No blocking issues` | Triage an open PR | `review.verdict` is `OK` with review time/url/sha |
| FL-T04 | CHANGES verdict | Latest marker review says `Changes requested` | Triage an open PR | `review.verdict` is `CHANGES`; review URL and sha parsed |
| FL-T05 | FAILED verdict | Latest marker review says `Review failed` | Triage an open PR | `review.verdict` is `FAILED`, not confused with a real review |
| FL-T06 | No review / old head | PR has no marker review comment | Triage an open PR | `review` is `null`; head sha and last commit date allow the 1h fallback |
| FL-T07 | Custom review markers | Review comment carries a project-specific marker | Run script with second argument regex | Custom marker is matched and parsed; default run does not match it |
| FL-T08 | Follow and fix-mention parsing | PR has `Agent <name> is following this PR` and `@<agent> fix ...` comments | Triage PR | `follow.agent` and `fixMention.text` populated from the newest matching comments |
| FL-T09 | Malformed/missing follow agent | Follow comment matches phrase but has no `Agent <name>` prefix | Triage PR | Script still emits JSON with `follow.agent` null instead of dropping the line |
| FL-T10 | Error handling | `gh` fails for auth/API or comments endpoint on one PR | Triage | Reports failure clearly (non-zero or explicit error) and does not silently emit a misleading all-null review for failed reads |
| FL-T11 | Self-test | Scripts present | Run `bash scripts/test-triage-prs.sh` | Self-test passes and asserts verdict/follow/fix parsing plus missing-repo rejection |
| FL-T12 | Stale review detection | Latest review sha differs from current head sha | Follow PR triage logic | Review is treated as stale/unreviewed for the current head, not as a current verdict |
| FL-T13 | Stacked base / conflict | PR base is not default branch or has merge conflicts | Follow PR triage logic | Reported blocked by stacked base/conflict, with no self-review verdict claiming code is ready |
| FL-T14 | Extended PR snapshot | PR has checks, labels, review decision, latest reviews, and requested reviewers | Run `triage-prs.sh` | JSON includes `mergeStateStatus`, `labels`, `reviewDecision`, `reviews`, `reviewRequests`, per-check entries, and `checksSummary` totals |
| FL-T15 | Status and check-run normalization | PR mixes CheckRun and StatusContext entries | Run `triage-prs.sh` | Both normalize into `checks`; pending/failure/success/skipped counts are correct |
| FL-T16 | Tests pass | Scripts checked out | Run `bash scripts/test-triage-prs.sh`, `test-factory-state.sh`, `test-notify.sh` | All self-tests pass |

## State, locks, and notifications

| ID | Scenario | Preconditions | Steps | Expected result |
|---|---|---|---|---|
| FL-ST01 | Duplicate action idempotency | State initialized | Run `factory-state.sh once key` twice | First succeeds, second exits non-zero; `forget key` allows it again |
| FL-ST02 | Cursor persistence | State initialized | `cursor set mergedSince <ts>`, then `cursor get mergedSince` | Returns saved timestamp across runs |
| FL-ST03 | Lock contention | State initialized | Runner A locks `pr:7` with TTL; Runner B tries same lock | B exits non-zero and names holder; B does not act |
| FL-ST04 | Lease expiry reclaim | Runner A lock TTL elapsed | Runner B locks same key | Expired lock is reclaimed by B |
| FL-ST05 | Wrong owner unlock | Lock held by A | B runs `unlock key B` | Fails and keeps lock |
| FL-ST06 | Concurrent state writes | State initialized | Run parallel `update` increments | All updates serialized; final count equals number of updates; JSON remains valid |
| FL-ST07 | Audit log | State initialized | Run actions / `audit` | Append-only JSON lines with timestamp, action, detail; no secrets |
| FL-ST08 | Dry-run state safety | State initialized, dry-run on | Run update/once/lock/audit | State unchanged, keys/leases not recorded, audit only printed; later real action still allowed |
| FL-N01 | Notification dedupe | State initialized | `notify.sh same-key msg` twice | Command/hook called once; second suppressed |
| FL-N02 | Notification retry after failure | State initialized | `FACTORY_NOTIFY_CMD` fails once then succeeds | Failed key is forgotten and retried on next call |
| FL-N03 | Notification dry-run | State initialized, dry-run on | `notify.sh key msg` | Prints dry-run line only; no command call, no key recorded |
| FL-N04 | Stuck ticket notification | Stuck ticket found | Run pass 2b twice with same ticket update | User notified once per `ticket-stuck:<KEY>:<updatedAt>` key |
| FL-N05 | Blocked/failed PR notification | PR blocked, failed review, or fix attempts exhausted | Run passes repeatedly | One notification per head/reason key; escalation at `max_fix_attempts` |

## Loop passes

| ID | Scenario | Preconditions | Steps | Expected result |
|---|---|---|---|---|
| FL-L01 | Readiness question answered | Ticket has readiness label and numbered questions derivable from code | Run pass 5 | Answers every question in a Jira comment, removes label only when all are answered |
| FL-L02 | Readiness needs product decision | Question cannot be derived from repo | Run pass 5 | Leaves label, asks user |
| FL-L03 | Readiness description conflict | Answer differs from current ticket description | Run pass 5 | Asks user before editing the description |
| FL-L04 | Stale readiness label | Old readiness comments, ticket already has open/merged PR | Run pass 5 | Does not remove label; asks user |
| FL-L05 | PR OK | Latest review verdict `OK` | Run pass 2/3 | Reports PR ready for user review/merge; makes no comment and does not merge |
| FL-L06 | PR CHANGES in agent mode | Verdict `CHANGES`, no follow comment, agents configured | Run pass 2/3 | Chooses agent with free slot (max 2 active tickets each), posts `@<agent> fix the issues in the comment <url>`; waits if already followed |
| FL-L07 | PR CHANGES in self mode | Verdict `CHANGES`, no agents configured | Run pass 2/3 | Does not mention an agent; fixes PR itself (via `speckit-auto --pr-fix` or worktree fix) |
| FL-L08 | Failed review / unreviewed | Verdict `FAILED` or none after 1h from head | Run pass 2/3 | Reports failed agent once; reviews PR itself with `<!-- factory-loop-review sha=<sha7> -->` marker and required verdict wording |
| FL-L09 | Stuck fix timeout | Agent mode, `CHANGES` or `@agent fix` with no new commit for 2.5h | Run pass 2/3 | Takes over fix in worktree, merges latest default branch, runs repo checks before push |
| FL-L10 | CI noise ignored | PR only fails GitHub Actions billing or Vercel preview limits | Run pass 2/3 | Ignores infra/billing failure, not treated as code failure |
| FL-L11 | Stuck tickets | In Progress ticket old enough (`stale_hours`) | Run pass 2b | Lists ticket for user validation, does not change status, marks open PR if any |
| FL-L12 | Post-merge covered | Merged PR links Jira ticket and default branch covers all acceptance criteria | Run pass 4 | Moves ticket to `done_status` through Jira MCP |
| FL-L13 | Post-merge gaps / no link | Merged PR misses criteria or links no ticket | Run pass 4 | Handles gaps (pass 1) or reports; no Jira change when no link |
| FL-L14 | Over open-PR limit | Open PR count > `max_open_prs` | Run pass 1 | Starts no new ticket/PR work and says why |
| FL-L15 | Assignment in agent mode | Agents configured, under limit | Run pass 1 | Takes next To Do ticket by priority, skips unclear/delivered, applies labels/assignee, moves to In Progress |
| FL-L16 | Self-implement ticket | No agents, under limit, clear To Do ticket | Run pass 1 | Moves ticket to In Progress, implements via `speckit-auto` or direct worktree, verifies with `create-verification-skill`, opens PR linking ticket, adds no agent labels/mentions |
| FL-L17 | Report and schedule | End of pass | Inspect final report and runtime | Reports open PR count, ready/waiting/taken-over PRs, tickets moved/implemented, questions, and what was not checked; uses runtime schedule or runs one pass and says so |
| FL-L18 | Bounded fix attempts | PR keeps returning `CHANGES` | Dispatch/fix for each new attempt | Attempts increment in state; at `max_fix_attempts` loop stops, notifies once, and does not dispatch again for that head |
| FL-L19 | Attempt reset on new head | PR head SHA changes | Triage and fix | Fix attempt count resets for the new head; stale review is ignored |
| FL-L20 | Concurrent runners | Two loop passes run together | Both triage same PR/ticket | One holds lock and acts; the other skips locked item and reports it |
| FL-L21 | Agent timeout takeover | Agent mode, follow mention older than `agent_timeout_hours`, no new commit | Run pass 2/3 | Loop takes over fix in worktree, subject to PR lock and fix-attempt budget |
| FL-L22 | Post-merge cursor dedupe | PRs merged before saved cursor | Run pass 4 twice | Only PRs merged after cursor are processed; cursor advances after pass |
| FL-L23 | Dry-run external writes | Dry-run enabled with actionable PR/ticket | Run full pass | No comments, mentions, labels, transitions, pushes, or state/lock/idempotency changes; report lists would-be actions |
| FL-L24 | Idempotent review/fix writes | Same head SHA/action processed twice | Run pass 2/3 twice | `review:<repo>:<pr>:<sha7>` and fix keys skip duplicate PR comments/mentions |

## Platform and docs

| ID | Scenario | Preconditions | Steps | Expected result |
|---|---|---|---|---|
| FL-P01 | Validator | Repo checkout | Run `python3 tools/validate_skills.py` | `factory-loop` passes with no errors |
| FL-P02 | Shell syntax | Scripts present | Run `bash -n` on factory-loop scripts | Exit 0 |
| FL-P03 | OpenCode command template | Installed command template | Inspect/trigger `/factory-loop` | Directs agent to load skill with arguments, asks setup questions, confirms, and explains loop/single-pass behavior |
| FL-P04 | README dependencies | Repo docs | Read factory-loop README | Documents required `speckit-auto`, `speckit-code-review`, `how`, `create-verification-skill` and optional `ticketpilot.dev` |
| FL-P05 | Host portability | Skill installed in supported dirs | Run setup/triage on OpenCode and other hosts | Uses generic shell/gh/Jira MCP tools; no host-only hard dependency |
