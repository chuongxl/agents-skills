# GitHub Issue Intake

Load **only** on an `--issue` run whose URL is `https://<host>/<owner>/<repo>/issues/<n>`.
Replaces the Jira intake in Stage 01 §5; nothing else in the pipeline changes.

1. **Validate.** `<n>` is a positive integer. A `/pull/<n>` URL → report that PRs go through
   `--pr-fix` and stop.
2. **Fetch** read-only: `gh issue view <n> -R <owner>/<repo> --comments` (add `--hostname <host>`
   for GitHub Enterprise). Auth, 404 or rate-limit failure → report it without printing tokens
   and stop.
3. **Compact** into the same four values as Jira intake:
   - **Brief**: title, goal (first paragraph of the body), acceptance criteria (task-list items
     `- [ ]` and any "Acceptance"/"Expected" section, verbatim), constraints, labels, state.
     Include at most the 10 most recent comments that add requirements or decisions.
   - **Ticket key**: `GH-<n>` (`issue_id` = `gh-<n>`).
   - **Open questions**: gaps the issue leaves (unclear scope, missing acceptance criteria).
   - **Snapshot path**: write the full-fidelity snapshot to `ticket_output_path`
     (`.speckit/intake/<issue_id>-ticket.md`): header (URL, key, title, state, labels,
     assignees, milestone), body, then comments with author and date.

Return exactly those four values to Stage 01 and continue in the same turn.
