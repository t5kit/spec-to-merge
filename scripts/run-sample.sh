#!/usr/bin/env bash
# Run the pipeline on a fresh copy of examples/sample-project, up to and
# including the given agent.
#
# Usage: scripts/run-sample.sh [agent]     (default: the last agent below)
#
# Each run copies the example to a new temporary directory, so this
# repository never changes. Later agents need the output of earlier ones,
# which is why the whole pipeline runs up to the requested agent.
set -euo pipefail

# Pipeline order. Add agents here as they are implemented.
pipeline=(spec-normalizer issue-planner)

root="$(cd "$(dirname "$0")/.." && pwd -P)"
last="${1:-${pipeline[${#pipeline[@]}-1]}}"

agents=()
for a in "${pipeline[@]}"; do
  agents+=("$a")
  [[ "$a" == "$last" ]] && break
done
[[ "${agents[${#agents[@]}-1]}" == "$last" ]] || {
  echo "run-sample: unknown agent '$last' (known: ${pipeline[*]})" >&2
  exit 2
}

tmp_base="${TMPDIR:-/tmp}"
target="$(mktemp -d "${tmp_base%/}/s2m-sample.XXXXXX")"
cp -R "$root/examples/sample-project/." "$target/"
rm -rf "$target/spec"
echo "run-sample: sample copied to $target" >&2

for a in "${agents[@]}"; do
  echo "run-sample: running $a" >&2
  [[ "$a" == "${agents[0]}" ]] || printf '\n---\n\n'
  "$root/scripts/run-agent.sh" "$a" "$target"
done
