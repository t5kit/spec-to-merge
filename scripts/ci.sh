#!/usr/bin/env bash
# Shell helpers for the spec-to-merge GitHub workflows.
#
# Usage: ci.sh <command> [args]
#
#   setup                    install Python deps and the Claude Code CLI, read
#                            .spec-to-merge.yml, write step outputs: run, spec,
#                            inbox, prefix, budget, max_fix, max_rounds,
#                            merge_method, base_branch
#   needs-normalize          print "true" if the inbox changed since
#                            sources.yml or feedback.yml has open entries
#   spec-changed BEFORE AFTER
#                            print "true" if requirements, questions or
#                            decisions changed between two commits
#   guard spec|code|answer   fail if the working tree changes files the mode
#                            does not allow (see below)
#   open-pr BRANCH TITLE BODY_FILE [LABEL]
#                            commit everything on BRANCH, push, open a PR,
#                            enable auto-merge; print the PR number
#   push-current MESSAGE     commit everything on the checked-out branch and
#                            push it
#   push-merge MESSAGE       fold the working tree into the merge commit at
#                            HEAD (made by the conflicts job), take it over as
#                            the bot, and push the checked-out branch
#
# Environment for open-pr / push-current: GH_TOKEN (App token), APP_SLUG,
# S2M_AGENT (commit trailer), GITHUB_REPOSITORY, optional S2M_MERGE_METHOD
# (squash | merge | rebase).
#
# Guard modes:
#   spec  only files under the spec directory may change
#   code  anything except .github/, .spec-to-merge.yml and the spec
#         directory; new files under <spec>/questions/ and changes to
#         <spec>/feedback.yml are allowed
#   answer  existing requirements, new decisions, new questions, the
#         glossary, and the question file named by S2M_QUESTION (Q-xxx)
set -euo pipefail

tools="$(cd "$(dirname "$0")/.." && pwd -P)"

cfg() {  # cfg <python expression on c> <default>
  python3 - "$1" "$2" <<'PY'
import sys, os, yaml
c = yaml.safe_load(open(".spec-to-merge.yml")) if os.path.exists(".spec-to-merge.yml") else {}
c = c or {}
try:
    v = eval(sys.argv[1], {"c": c})
except Exception:
    v = None
print(sys.argv[2] if v in (None, "") else str(v).rstrip("/"))
PY
}

spec_dir() { cfg 'c.get("spec_dir")' spec; }

out() { echo "$1=$2" >> "${GITHUB_OUTPUT:-/dev/stdout}"; }

cmd_setup() {
  python3 -m pip install -q pyyaml
  npm install -g -s @anthropic-ai/claude-code
  local paused
  paused="$(cfg 'c.get("paused")' false)"
  out run "$([[ "$paused" == "True" || "$paused" == "true" ]] && echo false || echo true)"
  out spec "$(spec_dir)"
  out inbox "$(cfg '(c.get("inbox") or {}).get("path")' inbox)"
  out prefix "$(cfg '(c.get("labels") or {}).get("prefix")' 's2m:')"
  out budget "$(cfg '(c.get("limits") or {}).get("per_run_budget_usd")' 5)"
  out max_fix "$(cfg '(c.get("limits") or {}).get("max_fix_attempts")' 3)"
  out max_rounds "$(cfg '(c.get("limits") or {}).get("max_review_rounds")' 3)"
  out merge_method "$(cfg '(c.get("merge") or {}).get("method")' squash)"
  out base_branch "$(git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||' || echo main)"
  [[ "$paused" == "True" || "$paused" == "true" ]] && echo "spec-to-merge is paused (.spec-to-merge.yml: paused: true)"
  return 0
}

cmd_needs_normalize() {
  python3 - "$(spec_dir)" "$(cfg '(c.get("inbox") or {}).get("path")' inbox)" <<'PY'
import hashlib, os, sys, yaml
spec, inbox = sys.argv[1], sys.argv[2]
def load(p):
    return (yaml.safe_load(open(p)) or {}) if os.path.exists(p) else {}
known = {s["path"]: s.get("sha256") for s in load(f"{spec}/sources.yml").get("sources") or []}
current = {}
for root, _, files in os.walk(inbox):
    for f in files:
        if not f.startswith("."):
            p = os.path.join(root, f)
            current[p] = hashlib.sha256(open(p, "rb").read()).hexdigest()
open_fb = [e for e in load(f"{spec}/feedback.yml").get("feedback") or [] if e.get("status") == "open"]
print("true" if current != known or open_fb else "false")
PY
}

cmd_spec_changed() {
  local before="$1" after="$2" spec
  spec="$(spec_dir)"
  if [[ "$before" =~ ^0+$ ]] || ! git cat-file -e "$before" 2>/dev/null; then
    echo true; return
  fi
  if git diff --name-only "$before" "$after" -- "$spec/requirements" "$spec/questions" "$spec/decisions" | grep -q .; then
    echo true
  else
    echo false
  fi
}

changed_files() {  # tracked changes and untracked files, one per line
  git status --porcelain --untracked-files=all | sed 's/^...//; s/.* -> //'
}

cmd_guard() {
  local mode="$1" spec bad=()
  spec="$(spec_dir)"
  while IFS= read -r f; do
    [[ -z "$f" ]] && continue
    case "$mode" in
      spec) [[ "$f" == "$spec/"* ]] || bad+=("$f") ;;
      code)
        case "$f" in
          .github/*|.spec-to-merge.yml) bad+=("$f") ;;
          "$spec/feedback.yml") ;;
          "$spec/questions/"*)
            git cat-file -e "HEAD:$f" 2>/dev/null && bad+=("$f (existing question)") ;;
          "$spec/"*) bad+=("$f") ;;
        esac ;;
      answer)
        case "$f" in
          "$spec/questions/${S2M_QUESTION:?S2M_QUESTION is required}.md"|"$spec/glossary.md") ;;
          "$spec/requirements/"*)
            git cat-file -e "HEAD:$f" 2>/dev/null || bad+=("$f (new requirement)") ;;
          "$spec/questions/"*|"$spec/decisions/"*)
            git cat-file -e "HEAD:$f" 2>/dev/null && bad+=("$f (existing file)") ;;
          *) bad+=("$f") ;;
        esac ;;
      *) echo "ci.sh: unknown guard mode $mode" >&2; exit 2 ;;
    esac
  done < <(changed_files)
  if [[ ${#bad[@]} -gt 0 ]]; then
    echo "ci.sh: the agent changed files it may not change:" >&2
    printf '  %s\n' "${bad[@]}" >&2
    exit 1
  fi
}

git_identity() {
  : "${GH_TOKEN:?GH_TOKEN is required}" "${APP_SLUG:?APP_SLUG is required}"
  local id
  id="$(gh api "users/${APP_SLUG}%5Bbot%5D" --jq .id)"
  git config user.name "${APP_SLUG}[bot]"
  git config user.email "${id}+${APP_SLUG}[bot]@users.noreply.github.com"
  git remote set-url origin "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
}

commit_all() {
  git add -A
  git commit -q -F - <<EOF
$1

S2M-Agent: ${S2M_AGENT:?S2M_AGENT is required}
EOF
}

cmd_open_pr() {
  local branch="$1" title="$2" body="$3" label="${4:-}" url
  git_identity
  git switch -q -c "$branch"
  commit_all "$title"
  git push -q origin "$branch"
  url="$(gh pr create --head "$branch" --title "$title" --body-file "$body" ${label:+--label "$label"})"
  # Turning on auto-merge right after the PR is created sometimes fails with
  # a transient GraphQL error, so try a few times before giving up. The PR
  # exists either way, so its number is still printed.
  local wait
  for wait in 3 6 12 24 0; do
    gh pr merge "$url" --auto "--${S2M_MERGE_METHOD:-squash}" >/dev/null && break
    if [ "$wait" = 0 ]; then
      echo "::warning::Could not turn on auto-merge for $url"
      gh pr comment "$url" --body "Auto-merge could not be turned on for this PR. Turn it on, or merge it, by hand." >/dev/null || true
      break
    fi
    sleep "$wait"
  done
  basename "$url"
}

cmd_push_current() {
  git_identity
  commit_all "$1"
  git push -q origin "HEAD:$(git rev-parse --abbrev-ref HEAD)"
}

cmd_push_merge() {
  git rev-parse -q --verify HEAD^2 >/dev/null || { echo "ci.sh: HEAD is not a merge commit" >&2; exit 1; }
  git_identity
  git add -A
  git commit -q --amend --reset-author -F - <<EOF
$1

S2M-Agent: ${S2M_AGENT:?S2M_AGENT is required}
EOF
  git push -q origin "HEAD:$(git rev-parse --abbrev-ref HEAD)"
}

cmd="${1:-}"; shift || true
case "$cmd" in
  setup) cmd_setup ;;
  needs-normalize) cmd_needs_normalize ;;
  spec-changed) cmd_spec_changed "$@" ;;
  guard) cmd_guard "$@" ;;
  open-pr) cmd_open_pr "$@" ;;
  push-current) cmd_push_current "$@" ;;
  push-merge) cmd_push_merge "$@" ;;
  *) sed -n '2,35p' "$0" >&2; exit 2 ;;
esac
