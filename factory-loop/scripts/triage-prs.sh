#!/bin/bash
# One JSON line per open PR: head sha/time, base/stacked/mergeable/draft, latest review verdict
# (with stale flag), PR-follow comment, and last @agent fix mention.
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

prs=$(gh pr list -R "$repo" --state open --limit 100 --json number --jq '.[].number') || {
  echo "error: failed to list open PRs for $repo" >&2
  exit 1
}
default_branch=$(gh repo view "$repo" --json defaultBranchRef --jq .defaultBranchRef.name 2>/dev/null || true)
failures=0

emit_error() {
  jq -n -c --arg n "$1" --arg e "$2" '{pr:$n, error:$e}'
  failures=$((failures + 1))
}

for n in $prs; do
  if ! fields=$(gh pr view "$n" -R "$repo" \
    --json headRefOid,commits,baseRefName,mergeable,isDraft \
    --jq '[.headRefOid[0:7], .commits[-1].committedDate, .baseRefName, .mergeable, .isDraft]|@tsv' 2>/dev/null); then
    echo "error: failed to read PR $n" >&2
    emit_error "$n" "failed to read PR"
    continue
  fi
  IFS=$'\t' read -r head_sha head_at base mergeable draft <<< "$fields"

  if ! comments=$(gh api "repos/$repo/issues/$n/comments" --paginate --jq '.[]' 2>/dev/null); then
    echo "error: failed to read comments for PR $n" >&2
    emit_error "$n" "failed to read PR comments"
    continue
  fi

  if ! line=$(printf '%s' "$comments" | jq -s -c \
    --arg n "$n" --arg headSha "$head_sha" --arg headAt "$head_at" \
    --arg base "$base" --arg mergeable "$mergeable" --arg draft "$draft" \
    --arg defaultBranch "$default_branch" --arg markers "$markers" '
    (map(select(((.body // "") | test($markers)))) | last) as $r
    | (map(select((.body // "") | test("is following this PR"))) | last) as $f
    | (map(select((.body // "") | test("^@\\S+ fix"))) | last) as $m
    | {
        pr: $n,
        headSha: $headSha,
        headAt: $headAt,
        base: $base,
        stacked: (if $defaultBranch == "" then null else $base != $defaultBranch end),
        mergeable: $mergeable,
        draft: ($draft == "true"),
        review: ($r | if . == null then null else
          (.body // "") as $b
          | (($b | capture("sha=(?<s>[0-9a-f]{7})")? | .s) // null) as $rs
          | {
              at: .created_at,
              url: .html_url,
              sha: $rs,
              verdict: (
                if ($b | test("Review failed|ENOENT")) then "FAILED"
                elif ($b | test("Changes requested")) then "CHANGES"
                elif ($b | test("No blocking issues")) then "OK"
                else "PENDING_OR_CLAIM" end
              ),
              stale: (if $rs != null then $rs != $headSha
                      else ((.created_at // "") < $headAt) end)
            } end),
        follow: ($f | if . == null then null else
          {at: .created_at, agent: (((.body // "") | capture("Agent (?<a>\\S+)")? | .a) // null)} end),
        fixMention: ($m | if . == null then null else
          {at: .created_at, text: ((.body // "")[0:80])} end)
      }' 2>/dev/null); then
    echo "error: failed to parse triage data for PR $n" >&2
    emit_error "$n" "failed to parse triage data"
    continue
  fi
  printf '%s\n' "$line"
done

[ "$failures" -eq 0 ] || exit 1
