# GitHub Issue Intake

1. **Validate.** URL is `https://<host>/<owner>/<repo>/issues/<n>`, `<n>` a positive integer. A
   `/pull/<n>` URL → report that PRs go through `--pr-fix` and stop.
2. **Fetch** read-only: `gh issue view <n> -R <host>/<owner>/<repo> --comments`. Auth, 404 or
   rate-limit failure → report it without printing tokens and stop.
3. **Compact** into the same four values as Jira intake (brief, ticket key, open questions,
   snapshot path), with these differences:
   - Brief: title, goal (first paragraph), acceptance criteria (`- [ ]` items and any
     "Acceptance"/"Expected" section, verbatim), constraints, labels, state, and at most the 10
     most recent comments that add requirements or decisions.
   - Ticket key `GH-<n>` (`issue_id` = `gh-<n>`).
   - Snapshot at `ticket_output_path`: header (URL, key, title, state, labels, assignees,
     milestone), body, then comments with author and date.

Return the four values to Stage 01 and continue in the same turn.
