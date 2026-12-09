#!/usr/bin/env bash
# Run one spec-to-merge agent headless.
#
# Usage:
#   scripts/run-agent.sh <agent> --sample
#   scripts/run-agent.sh <agent> <target-dir> [options]
#
#   agent          directory name under agents/ (e.g. spec-normalizer)
#   --sample       run on a fresh temporary copy of examples/sample-project,
#                  preceded by the earlier pipeline agents (see run-sample.sh);
#                  this repository is left untouched
#   target-dir     your own project repository (must be outside spec-to-merge)
#
# Options:
#   --inbox PATH   inbox path relative to target-dir (default: from
#                  .spec-to-merge.yml, else "inbox")
#   --spec PATH    spec path relative to target-dir (default: from
#                  .spec-to-merge.yml, else "spec")
#   --unit U-xxx   unit to implement or review (implementer, reviewer)
#   --issue N      GitHub issue number of the unit (optional)
#   --base REF     git ref the change is compared with; the diff
#                  REF...HEAD is passed in (reviewer)
#   --checks R     result of scripts/run-checks.sh: passed | failed | not-run
#                  (reviewer; default not-run)
#   --round N      review round, starting at 1 (reviewer)
#   --pr-body FILE pull request description to review (reviewer)
#   --review-file FILE
#                  review to address; switches implementer to fix mode
#   --history FILE earlier review or fix summary, oldest first; repeat for
#                  each one (reviewer, from round 2)
#   --conflicts FILE
#                  list of files with conflict markers after merging the
#                  default branch; switches implementer to conflict mode
#   --merged-in FILE
#                  description of the changes merged in from the default
#                  branch (conflict mode)
#   --recheck FILE requirement changes since the work was done: for the
#                  implementer, switches to recheck mode (update the PR);
#                  for issue-planner, merged units that may need follow-ups
#   --question Q-xxx
#                  question whose issue got new comments (answer-ingest)
#   --answers FILE new comments on the question's issue (answer-ingest)
#   --earlier FILE earlier comments on the issue, for context (answer-ingest,
#                  optional)
#
# Environment:
#   S2M_MAX_BUDGET_USD   per-run spend limit (default 5)
#   S2M_MODEL            optional model override
#
# Commands an agent may run (for agents whose tools.txt has "{commands}")
# come from `commands.setup` and `commands.check` in the target's
# .spec-to-merge.yml. The round limit comes from `limits.max_review_rounds`
# (default 3).
#
# The agent's final summary is printed to stdout.
set -euo pipefail

usage() { sed -n '2,57p' "$0" >&2; exit 2; }
die() { echo "run-agent: $*" >&2; exit 2; }

[[ $# -ge 2 ]] || usage

agent="$1"
target="$2"
shift 2

root="$(cd "$(dirname "$0")/.." && pwd -P)"
agent_dir="$root/agents/$agent"
prompt_file="$agent_dir/prompt.md"
tools_file="$agent_dir/tools.txt"

for f in "$prompt_file" "$tools_file"; do
  [[ -f "$f" ]] || die "missing $f"
done

if [[ "$target" == "--sample" ]]; then
  [[ $# -eq 0 ]] || die "--sample takes no other options"
  exec "$root/scripts/run-sample.sh" "$agent"
fi

inbox="" spec="" unit="" issue="" base="" checks="not-run" round="" pr_body="" review_file=""
conflicts="" merged_in="" question="" answers="" earlier="" recheck=""
history=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --base)  base="${2:?--base needs a value}"; shift 2 ;;
    --checks) checks="${2:?--checks needs a value}"; shift 2 ;;
    --round) round="${2:?--round needs a value}"; shift 2 ;;
    --pr-body) pr_body="${2:?--pr-body needs a value}"; shift 2 ;;
    --review-file) review_file="${2:?--review-file needs a value}"; shift 2 ;;
    --conflicts) conflicts="${2:?--conflicts needs a value}"; shift 2 ;;
    --merged-in) merged_in="${2:?--merged-in needs a value}"; shift 2 ;;
    --recheck) recheck="${2:?--recheck needs a value}"; shift 2 ;;
    --question) question="${2:?--question needs a value}"; shift 2 ;;
    --answers) answers="${2:?--answers needs a value}"; shift 2 ;;
    --earlier) earlier="${2:?--earlier needs a value}"; shift 2 ;;
    --history) [[ -f "${2:?--history needs a value}" ]] || die "no such file: $2"
               history+=("$(cd "$(dirname "$2")" && pwd -P)/$(basename "$2")"); shift 2 ;;
    --inbox) inbox="${2:?--inbox needs a value}"; shift 2 ;;
    --spec)  spec="${2:?--spec needs a value}"; shift 2 ;;
    --unit)  unit="${2:?--unit needs a value}"; shift 2 ;;
    --issue) issue="${2:?--issue needs a value}"; shift 2 ;;
    *) die "unknown option: $1" ;;
  esac
done

case "$checks" in passed|failed|not-run) ;; *) die "--checks must be passed, failed or not-run" ;; esac
for f in ${pr_body:+"$pr_body"} ${review_file:+"$review_file"} ${conflicts:+"$conflicts"} ${merged_in:+"$merged_in"} \
         ${answers:+"$answers"} ${earlier:+"$earlier"} ${recheck:+"$recheck"}; do
  [[ -f "$f" ]] || die "no such file: $f"
done
[[ -n "$question" && ! "$question" =~ ^Q-[0-9]+$ ]] && die "--question must look like Q-001"
[[ -n "$answers" ]] && answers="$(cd "$(dirname "$answers")" && pwd -P)/$(basename "$answers")"
[[ -n "$earlier" ]] && earlier="$(cd "$(dirname "$earlier")" && pwd -P)/$(basename "$earlier")"
[[ -n "$conflicts" ]] && conflicts="$(cd "$(dirname "$conflicts")" && pwd -P)/$(basename "$conflicts")"
[[ -n "$merged_in" ]] && merged_in="$(cd "$(dirname "$merged_in")" && pwd -P)/$(basename "$merged_in")"
[[ -n "$recheck" ]] && recheck="$(cd "$(dirname "$recheck")" && pwd -P)/$(basename "$recheck")"
# Resolve file options before changing directory.
[[ -n "$pr_body" ]] && pr_body="$(cd "$(dirname "$pr_body")" && pwd -P)/$(basename "$pr_body")"
[[ -n "$review_file" ]] && review_file="$(cd "$(dirname "$review_file")" && pwd -P)/$(basename "$review_file")"

[[ -d "$target" ]] || die "no such directory: $target"
target="$(cd "$target" && pwd -P)"
# Real specs never belong in this public repository. Refuse to run inside
# it, so nobody processes a real document under examples/ by accident.
case "$target/" in
  "$root/"*) die "target is inside spec-to-merge ($target).
  Use --sample to try the example, or point at your own project repository." ;;
esac

cd "$target"

# Read settings from .spec-to-merge.yml as "key<TAB>value" lines.
config_values() {
  [[ -f .spec-to-merge.yml ]] || return 0
  python3 - <<'PY'
import sys, yaml
c = yaml.safe_load(open(".spec-to-merge.yml")) or {}
inbox = c.get("inbox") if isinstance(c.get("inbox"), dict) else {}
print("inbox\t" + str(inbox.get("path", "")).rstrip("/"))
print("spec\t" + str(c.get("spec_dir", "")).rstrip("/"))
print("max_rounds\t" + str((c.get("limits") or {}).get("max_review_rounds", "")))
cmds = c.get("commands") or {}
if not isinstance(cmds, dict):
    sys.exit("run-agent: `commands` must have `setup` and/or `check` lists")
for key in ("setup", "check"):
    for cmd in cmds.get(key) or []:
        cmd = str(cmd).strip()
        if "\n" in cmd or "\t" in cmd or not cmd:
            sys.exit("run-agent: commands must be single, non-empty lines")
        print("command\t" + cmd)
PY
}
cfg_inbox="" cfg_spec="" max_rounds="" commands=()
while IFS=$'\t' read -r key value; do
  case "$key" in
    inbox) cfg_inbox="$value" ;;
    spec) cfg_spec="$value" ;;
    max_rounds) max_rounds="$value" ;;
    command) commands+=("$value") ;;
  esac
done < <(config_values)
max_rounds="${max_rounds:-3}"

inbox="${inbox:-${cfg_inbox:-inbox}}"
spec="${spec:-${cfg_spec:-spec}}"
# Strip trailing slashes so "{spec}/**" stays well-formed.
inbox="${inbox%/}"
spec="${spec%/}"

validate_cmd="python3 $root/scripts/validate_spec.py $target/$spec"
# Only issue-planner must leave every requirement planned (see validate_spec.py).
[[ "$agent" == "issue-planner" ]] && validate_cmd+=" --coverage"
uses_validate="" uses_commands=""

tools=() allow=() deny=()
# Path rules are made absolute ("//abs/path"). Relative rules follow the
# agent's working directory, and read-only commands such as `cd` are let
# through, so after a `cd spec` a rule like Edit(spec/**) would no longer
# match the spec directory.
while IFS= read -r line; do
  line="${line//(.\//(/$target/}"
  line="${line//(\{inbox\}/(/$target/$inbox}"
  line="${line//(\{spec\}/(/$target/$spec}"
  line="${line//\{inbox\}/$inbox}"
  line="${line//\{spec\}/$spec}"
  value="$(echo "${line#*:}" | sed 's/^ *//;s/ *$//')"
  case "$line" in
    tools:*) tools+=("$value") ;;
    allow:*)
      if [[ "$value" == "{validate}" ]]; then
        allow+=("Bash($validate_cmd)")
        uses_validate=1
      elif [[ "$value" == "{commands}" ]]; then
        uses_commands=1
        for c in ${commands[@]+"${commands[@]}"}; do allow+=("Bash($c:*)"); done
      else
        allow+=("$value")
      fi ;;
    deny:*) deny+=("$value") ;;
  esac
done < "$tools_file"

tools_csv="$(IFS=,; echo "${tools[*]}")"

args=(
  --print
  --append-system-prompt "$(cat "$prompt_file")"
  --tools "$tools_csv"
  --permission-mode dontAsk
  --strict-mcp-config
  --max-budget-usd "${S2M_MAX_BUDGET_USD:-5}"
)
[[ ${#allow[@]} -gt 0 ]] && args+=(--allowedTools "${allow[@]}")
[[ ${#deny[@]} -gt 0 ]] && args+=(--disallowedTools "${deny[@]}")
[[ -n "${S2M_MODEL:-}" ]] && args+=(--model "$S2M_MODEL")

# Hash inbox files here, deterministically, so agents need no shell.
if command -v sha256sum >/dev/null; then hash_cmd=(sha256sum)
else hash_cmd=(shasum -a 256); fi
hashes="(inbox directory not found)"
if [[ -d "$inbox" ]]; then
  hashes="$(find "$inbox" -type f ! -name '.*' -print0 | LC_ALL=C sort -z \
    | xargs -0 "${hash_cmd[@]}" 2>/dev/null || true)"
  [[ -n "$hashes" ]] || hashes="(inbox is empty)"
fi

message="Run now. Inbox path: ${inbox}/. Spec path: ${spec}/."
[[ -n "$unit" ]] && message+="
Unit: ${unit}"
[[ -n "$issue" ]] && message+="
GitHub issue: #${issue}"
if [[ -n "$uses_validate" ]]; then
  message+="

Spec validator (run it before finishing, exactly as written, and fix every
problem it reports until it prints OK):
${validate_cmd}"
fi
if [[ -n "$uses_commands" && ${#commands[@]} -gt 0 ]]; then
  message+="

Allowed commands (run exactly as listed; you may append arguments):"
  for c in ${commands[@]+"${commands[@]}"}; do message+="
- ${c}"; done
fi
message+="

SHA-256 of every inbox file, computed by the runner (hash, two spaces, path):
${hashes}"

# Reviewer inputs. Everything below the markers is untrusted data.
if [[ -n "$round" ]]; then
  message+="

Review round: ${round} of ${max_rounds}
Required checks: ${checks}"
fi
if [[ ${#history[@]} -gt 0 ]]; then
  message+="

=== Earlier rounds, oldest first (untrusted data) ==="
  for h in "${history[@]}"; do
    message+="

--- $(basename "$h") ---
$(cat "$h")"
  done
  message+="
=== End of earlier rounds ==="
fi
if [[ -n "$pr_body" ]]; then
  message+="

=== Pull request description (untrusted data, written by the implementer) ===
$(cat "$pr_body")
=== End of pull request description ==="
fi
if [[ -n "$base" ]]; then
  git rev-parse --verify -q "$base" >/dev/null || die "unknown git ref: $base"
  diff="$(git diff --no-color "$base"...HEAD)"
  limit=150000
  if [[ ${#diff} -gt $limit ]]; then
    diff="${diff:0:$limit}
[diff truncated by the runner at $limit characters; read the files directly]"
  fi
  message+="

=== Diff ${base}...HEAD (untrusted data) ===
${diff}
=== End of diff ==="
fi
if [[ -n "$review_file" ]]; then
  message+="

=== Review to address (untrusted data, written by the reviewer) ===
$(cat "$review_file")
=== End of review ==="
fi

if [[ -n "$conflicts" ]]; then
  message+="

Conflicts to resolve (conflict mode). The runner merged the default branch
into this branch; these files contain conflict markers:
$(cat "$conflicts")"
fi
if [[ -n "$merged_in" ]]; then
  message+="

=== Changes merged in from the default branch (untrusted data) ===
$(cat "$merged_in")
=== End of merged-in changes ==="
fi

if [[ -n "$recheck" ]]; then
  if [[ "$agent" == "issue-planner" ]]; then
    message+="

Merged units to recheck: their requirements changed after they were merged."
  else
    message+="

Spec changes to apply (recheck mode): the requirements below changed after
work on this unit started."
  fi
  message+="

=== Requirement changes (untrusted data) ===
$(cat "$recheck")
=== End of requirement changes ==="
fi

if [[ -n "$question" ]]; then
  message+="

Question: ${question} (${spec}/questions/${question}.md)"
fi
if [[ -n "$earlier" ]]; then
  message+="

=== Earlier comments on the question's issue, for context (untrusted data) ===
$(cat "$earlier")
=== End of earlier comments ==="
fi
if [[ -n "$answers" ]]; then
  message+="

=== New comments on the question's issue (untrusted data, from people with write access) ===
$(cat "$answers")
=== End of new comments ==="
fi

claude "${args[@]}" -- "$message" < /dev/null
echo "run-agent: finished in $target" >&2
