#!/usr/bin/env bash
# Run one spec-to-merge agent headless.
#
# Usage:
#   scripts/run-agent.sh <agent> --sample
#   scripts/run-agent.sh <agent> <target-dir> [inbox-path] [spec-path]
#
#   agent        directory name under agents/ (e.g. spec-normalizer)
#   --sample     run on a fresh temporary copy of examples/sample-project,
#                preceded by the earlier pipeline agents (see run-sample.sh);
#                this repository is left untouched
#   target-dir   your own project repository (must be outside spec-to-merge)
#   inbox-path   relative to target-dir, default "inbox"
#   spec-path    relative to target-dir, default "spec"
#
# Environment:
#   S2M_MAX_BUDGET_USD   per-run spend limit (default 5)
#   S2M_MODEL            optional model override
#
# The agent's final summary is printed to stdout.
set -euo pipefail

usage() { sed -n '2,19p' "$0" >&2; exit 2; }
die() { echo "run-agent: $*" >&2; exit 2; }

[[ $# -ge 2 ]] || usage

agent="$1"
target="$2"
inbox="${3:-inbox}"
spec="${4:-spec}"

root="$(cd "$(dirname "$0")/.." && pwd -P)"
agent_dir="$root/agents/$agent"
prompt_file="$agent_dir/prompt.md"
tools_file="$agent_dir/tools.txt"

for f in "$prompt_file" "$tools_file"; do
  [[ -f "$f" ]] || die "missing $f"
done

if [[ "$target" == "--sample" ]]; then
  [[ $# -eq 2 ]] || die "--sample takes no inbox or spec path"
  exec "$root/scripts/run-sample.sh" "$agent"
else
  [[ -d "$target" ]] || die "no such directory: $target"
  target="$(cd "$target" && pwd -P)"
  # Real specs never belong in this public repository. Refuse to run inside
  # it, so nobody processes a real document under examples/ by accident.
  case "$target/" in
    "$root/"*) die "target is inside spec-to-merge ($target).
  Use --sample to try the example, or point at your own project repository." ;;
  esac
fi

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

# Hash inbox files here, deterministically, so agents need no shell.
if command -v sha256sum >/dev/null; then hash_cmd=(sha256sum)
else hash_cmd=(shasum -a 256); fi
hashes="(inbox directory not found)"
if [[ -d "$inbox" ]]; then
  hashes="$(find "$inbox" -type f ! -name '.*' -print0 | LC_ALL=C sort -z \
    | xargs -0 "${hash_cmd[@]}" 2>/dev/null || true)"
  [[ -n "$hashes" ]] || hashes="(inbox is empty)"
fi

message="Run now. Inbox path: ${inbox}/. Spec path: ${spec}/.

SHA-256 of every inbox file, computed by the runner (hash, two spaces, path):
${hashes}"

claude "${args[@]}" -- "$message" < /dev/null
echo "run-agent: output written to $target/$spec" >&2
