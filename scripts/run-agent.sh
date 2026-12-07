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
#   --unit U-xxx   unit to implement (implementer)
#   --issue N      GitHub issue number of the unit (implementer, optional)
#
# Environment:
#   S2M_MAX_BUDGET_USD   per-run spend limit (default 5)
#   S2M_MODEL            optional model override
#
# Commands an agent may run (for agents whose tools.txt has "{commands}")
# come from `commands:` in the target's .spec-to-merge.yml.
#
# The agent's final summary is printed to stdout.
set -euo pipefail

usage() { sed -n '2,29p' "$0" >&2; exit 2; }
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

inbox="" spec="" unit="" issue=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --inbox) inbox="${2:?--inbox needs a value}"; shift 2 ;;
    --spec)  spec="${2:?--spec needs a value}"; shift 2 ;;
    --unit)  unit="${2:?--unit needs a value}"; shift 2 ;;
    --issue) issue="${2:?--issue needs a value}"; shift 2 ;;
    *) die "unknown option: $1" ;;
  esac
done

[[ -d "$target" ]] || die "no such directory: $target"
target="$(cd "$target" && pwd -P)"
# Real specs never belong in this public repository. Refuse to run inside
# it, so nobody processes a real document under examples/ by accident.
case "$target/" in
  "$root/"*) die "target is inside spec-to-merge ($target).
  Use --sample to try the example, or point at your own project repository." ;;
esac

cd "$target"

# Read paths and commands from .spec-to-merge.yml (one value per line:
# inbox, spec, then commands).
config_values() {
  [[ -f .spec-to-merge.yml ]] || return 0
  python3 - <<'PY'
import sys, yaml
c = yaml.safe_load(open(".spec-to-merge.yml")) or {}
inbox = (c.get("inbox") or {}).get("path", "") if isinstance(c.get("inbox"), dict) else ""
print(str(inbox).rstrip("/"))
print(str(c.get("spec_dir", "")).rstrip("/"))
for cmd in c.get("commands") or []:
    cmd = str(cmd).strip()
    if "\n" in cmd or not cmd:
        sys.exit("run-agent: commands must be single, non-empty lines")
    print(cmd)
PY
}
cfg=()
while IFS= read -r line; do cfg+=("$line"); done < <(config_values)
cfg_inbox="" cfg_spec=""
[[ ${#cfg[@]} -gt 0 ]] && cfg_inbox="${cfg[0]}"
[[ ${#cfg[@]} -gt 1 ]] && cfg_spec="${cfg[1]}"
commands=()
[[ ${#cfg[@]} -gt 2 ]] && commands=("${cfg[@]:2}")

inbox="${inbox:-${cfg_inbox:-inbox}}"
spec="${spec:-${cfg_spec:-spec}}"
# Strip trailing slashes so "{spec}/**" stays well-formed.
inbox="${inbox%/}"
spec="${spec%/}"

validate_cmd="python3 $root/scripts/validate_spec.py $spec"
uses_validate="" uses_commands=""

tools=() allow=() deny=()
while IFS= read -r line; do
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
  --allowedTools "${allow[@]}"
  --permission-mode dontAsk
  --strict-mcp-config
  --max-budget-usd "${S2M_MAX_BUDGET_USD:-5}"
)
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

claude "${args[@]}" -- "$message" < /dev/null
echo "run-agent: finished in $target" >&2
