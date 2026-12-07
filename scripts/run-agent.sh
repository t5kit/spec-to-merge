#!/usr/bin/env bash
# Run one spec-to-merge agent headless against a target repository.
#
# Usage: scripts/run-agent.sh <agent> <target-dir> [inbox-path] [spec-path]
#
#   agent        directory name under agents/ (e.g. spec-normalizer)
#   target-dir   the target repository (or examples/sample-project)
#   inbox-path   relative to target-dir, default "inbox"
#   spec-path    relative to target-dir, default "spec"
#
# Environment:
#   S2M_MAX_BUDGET_USD   per-run spend limit (default 5)
#   S2M_MODEL            optional model override
#
# The agent's final summary is printed to stdout.
set -euo pipefail

if [[ $# -lt 2 ]]; then
  sed -n '2,15p' "$0" >&2
  exit 2
fi

agent="$1"
target="$2"
inbox="${3:-inbox}"
spec="${4:-spec}"

root="$(cd "$(dirname "$0")/.." && pwd)"
agent_dir="$root/agents/$agent"
prompt_file="$agent_dir/prompt.md"
tools_file="$agent_dir/tools.txt"

for f in "$prompt_file" "$tools_file"; do
  [[ -f "$f" ]] || { echo "missing $f" >&2; exit 2; }
done
[[ -d "$target" ]] || { echo "no such directory: $target" >&2; exit 2; }

# Strip trailing slashes so "{spec}/**" stays well-formed.
inbox="${inbox%/}"
spec="${spec%/}"

tools=()
allow=()
while IFS= read -r line; do
  line="${line//\{inbox\}/$inbox}"
  line="${line//\{spec\}/$spec}"
  case "$line" in
    tools:*) tools+=("$(echo "${line#tools:}" | xargs)") ;;
    allow:*) allow+=("$(echo "${line#allow:}" | sed 's/^ *//;s/ *$//')") ;;
  esac
done < "$tools_file"

tools_csv="$(IFS=,; echo "${tools[*]}")"

args=(
  --print
  --append-system-prompt "$(cat "$prompt_file")"
  --tools "$tools_csv"
  --allowedTools "${allow[@]}"
  --permission-mode dontAsk
  --strict-mcp-config
  --max-budget-usd "${S2M_MAX_BUDGET_USD:-5}"
)
[[ -n "${S2M_MODEL:-}" ]] && args+=(--model "$S2M_MODEL")

cd "$target"
claude "${args[@]}" -- "Run now. Inbox path: ${inbox}/. Spec path: ${spec}/."
