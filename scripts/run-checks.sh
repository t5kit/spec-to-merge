#!/usr/bin/env bash
# Run the target repository's setup and check commands, deterministically.
#
# Usage: scripts/run-checks.sh <target-dir> [log-file]
#
# Runs every command under `commands.setup`, then every command under
# `commands.check` from the target's .spec-to-merge.yml, in order, stopping
# at the first failure. Prints "passed" or "failed" on stdout; command output
# goes to the log file (default: stderr).
#
# This is what the workflow runs as the required check, and what the reviewer
# is told about. The reviewer never runs code itself.
set -uo pipefail

target="${1:?usage: run-checks.sh <target-dir> [log-file]}"
log="${2:-/dev/stderr}"
cd "$target" || exit 2

mapfile_compat() {  # bash 3.2 has no mapfile
  local line; cmds=()
  while IFS= read -r line; do [[ -n "$line" ]] && cmds+=("$line"); done
}

mapfile_compat < <(python3 - <<'PY'
import yaml
c = yaml.safe_load(open(".spec-to-merge.yml")) or {}
cmds = c.get("commands") or {}
for key in ("setup", "check"):
    for cmd in cmds.get(key) or []:
        print(str(cmd).strip())
PY
)

if [[ ${#cmds[@]} -eq 0 ]]; then
  echo "run-checks: no commands configured" >>"$log"
  echo "not-run"
  exit 0
fi

for c in "${cmds[@]}"; do
  echo "\$ $c" >>"$log"
  # Commands come from the repository's own config, reviewed like code.
  if ! bash -c "$c" >>"$log" 2>&1; then
    echo "run-checks: failed: $c" >>"$log"
    echo "failed"
    exit 0
  fi
done
echo "passed"
