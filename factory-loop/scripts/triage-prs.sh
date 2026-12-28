#!/bin/bash
# One JSON line per open PR: head sha + last commit time, latest review verdict,
# PR-follow comment, last @agent fix mention.
# Usage: triage-prs.sh <owner/repo> [review-marker-regex]
# Needs gh logged in (or GH_TOKEN/GITHUB_TOKEN) and jq.
set -uo pipefail
repo=${1:-}
if [ -z "$repo" ]; then
  echo "usage: $0 <owner/repo> [review-marker-regex]" >&2
  exit 2
fi
markers=${2:-agentops-client-review|agentops-client-claim|factory-loop-review}
command -v gh >/dev/null || { echo "error: gh CLI not found" >&2; exit 1; }
command -v jq >/dev/null || { echo "error: jq not found" >&2; exit 1; }

prs=$(gh pr list -R "$repo" --state open --limit 100 --json number --jq '.[].number') || exit 1
for n in $prs; do
  head=$(gh pr view "$n" -R "$repo" --json headRefOid,commits --jq '[.headRefOid[0:7], .commits[-1].committedDate]|@tsv') || continue
  gh api "repos/$repo/issues/$n/comments" --paginate --jq '.[]' | jq -s -c \
    --arg n "$n" --arg head "$head" --arg markers "$markers" '
    (map(select(.body|test($markers)))|last) as $r
    | (map(select(.body|test("is following this PR")))|last) as $f
    | {pr:$n, head:$head,
       review: ($r|if .==null then null else {at:.created_at, url:.html_url,
         sha:((.body|capture("sha=(?<s>[0-9a-f]{7})")?|.s)//null),
         verdict:(if (.body|test("Review failed")) then "FAILED"
                  elif (.body|test("No blocking issues")) then "OK"
                  elif (.body|test("Changes requested")) then "CHANGES"
                  else "PENDING_OR_CLAIM" end)} end),
       follow: ($f|if .==null then null else {at:.created_at, agent:((.body|capture("Agent (?<a>\\S+)")?|.a)//null)} end),
       fixMention: (map(select(.body|test("^@\\S+ fix")))|last|if .==null then null else {at:.created_at, text:.body[0:80]} end)}'
done
