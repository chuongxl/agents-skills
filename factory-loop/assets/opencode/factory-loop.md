---
description: Run the factory loop for a GitHub repo and Jira project
---

Load the `factory-loop` skill and run it with these arguments:

$ARGUMENTS

If the repository, Jira project, or `agentops-client` list is not provided, ask the setup
questions first, confirm the plan, then start the loop. If no agent names are given, run in self
mode and implement tickets and PR fixes directly. Use the runtime's loop or schedule feature for
the interval when available; otherwise run one pass and say so.
