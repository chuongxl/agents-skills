#!/bin/bash
# One JSON line per open PR: head sha/time, base/stacked/mergeable/draft, checks, labels,
# review decision/reviews/requests, latest review verdict (with stale flag), PR-follow comment,
# and last @agent fix mention.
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
tmpdir=$(mktemp -d) || exit 1
trap 'rm -rf "$tmpdir"' EXIT
failures=0

emit_error() {
  jq -n -c --arg n "$1" --arg e "$2" '{pr:$n, error:$e}'
  failures=$((failures + 1))
}

for n in $prs; do
  if ! gh pr view "$n" -R "$repo" \
    --json headRefOid,commits,baseRefName,mergeable,mergeStateStatus,isDraft,labels,reviewDecision,latestReviews,reviewRequests,statusCheckRollup \
    > "$tmpdir/pr.json" 2>/dev/null; then
    echo "error: failed to read PR $n" >&2
    emit_error "$n" "failed to read PR"
    continue
  fi
  if ! gh api "repos/$repo/issues/$n/comments" --paginate --jq '.[]' \
    > "$tmpdir/comments.jsonl" 2>/dev/null; then
    echo "error: failed to read comments for PR $n" >&2
    emit_error "$n" "failed to read PR comments"
    continue
  fi
  if ! jq -s '.' "$tmpdir/comments.jsonl" > "$tmpdir/comments.json" 2>/dev/null; then
    echo "error: failed to parse comments for PR $n" >&2
    emit_error "$n" "failed to parse PR comments"
    continue
  fi

  if ! line=$(jq -n -c \
    --arg n "$n" --arg defaultBranch "$default_branch" --arg markers "$markers" \
    --slurpfile pr "$tmpdir/pr.json" --slurpfile comments "$tmpdir/comments.json" '
    ($pr[0]) as $p
    | ($comments[0] // []) as $all
    | ($all | map(select(((.body // "") | test($markers)))) | last) as $r
    | ($all | map(select((.body // "") | test("is following this PR"))) | last) as $f
    | ($all | map(select((.body // "") | test("^@\\S+ fix"))) | last) as $m
    | ([ $p.statusCheckRollup[]? | {
          name: (.name // .context // "unknown"),
          status: (if .status then .status
                   elif (.state // "") == "PENDING" or (.state // "") == "" then "IN_PROGRESS"
                   else "COMPLETED" end),
          conclusion: (if .conclusion then .conclusion
                       elif (.state // "") == "SUCCESS" then "SUCCESS"
                       elif (.state // "") == "FAILURE" then "FAILURE"
                       elif (.state // "") == "ERROR" then "ERROR"
                       elif (.state // "") == "PENDING" then "PENDING"
                       else null end),
          workflow: (.workflowName // "")
        } ]) as $checks
    | {
        pr: $n,
        headSha: ($p.headRefOid[0:7]),
        headAt: ($p.commits[-1].committedDate),
        base: $p.baseRefName,
        stacked: (if $defaultBranch == "" then null else $p.baseRefName != $defaultBranch end),
        mergeable: $p.mergeable,
        mergeStateStatus: ($p.mergeStateStatus // ""),
        draft: ($p.isDraft == true),
        labels: ([$p.labels[]?.name] | sort),
        reviewDecision: ($p.reviewDecision // ""),
        reviews: ([$p.latestReviews[]? | {
          author: (.author.login // .author.name // ""),
          state: (.state // ""),
          at: (.submittedAt // "")
        }]),
        reviewRequests: ([$p.reviewRequests[]? | (.login // .name // "")] | map(select(. != ""))),
        checks: $checks,
        checksSummary: {
          total: ($checks | length),
          success: ([$checks[] | select(.conclusion == "SUCCESS")] | length),
          failure: ([$checks[] | select(.conclusion == "FAILURE" or .conclusion == "ERROR" or .conclusion == "TIMED_OUT" or .conclusion == "CANCELLED" or .conclusion == "ACTION_REQUIRED" or .conclusion == "STARTUP_FAILURE")] | length),
          pending: ([$checks[] | select(.status != "COMPLETED" or .conclusion == "PENDING")] | length),
          skipped: ([$checks[] | select(.conclusion == "SKIPPED" or .conclusion == "NEUTRAL")] | length)
        },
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
              stale: (if $rs != null then $rs != ($p.headRefOid[0:7])
                      else ((.created_at // "") < ($p.commits[-1].committedDate // "")) end)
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
