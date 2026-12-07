#!/usr/bin/env bash
# Run the pipeline on a fresh copy of examples/sample-project, up to and
# including the given agent.
#
# Usage: scripts/run-sample.sh [agent]     (default: the last agent below)
#
# Each run copies the example to a new temporary directory, so this
# repository never changes. Later agents need the output of earlier ones,
# which is why the whole pipeline runs up to the requested agent.
#
# The copy is a git repository with one commit per agent, so each agent's
# changes can be inspected with `git log -p` in the copy. For implementer,
# the first ready unit (scripts/ready_units.py) is implemented.
set -euo pipefail

# Pipeline order. Add agents here as they are implemented.
pipeline=(spec-normalizer issue-planner implementer)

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

git_c() {
  git -C "$target" -c user.name=s2m-sample -c user.email=sample@example.com "$@"
}
git -C "$target" init -q
printf '.venv/\n__pycache__/\n.pytest_cache/\n*.db\ninstance/\n' > "$target/.gitignore"
git_c add -A
git_c commit -q -m "sample: initial copy"

for a in "${agents[@]}"; do
  [[ "$a" == "${agents[0]}" ]] || printf '\n---\n\n'
  extra=()
  if [[ "$a" == "implementer" ]]; then
    unit="$(python3 "$root/scripts/ready_units.py" "$target/spec" | head -1)"
    if [[ -z "$unit" ]]; then
      echo "run-sample: no ready unit to implement" >&2
      exit 1
    fi
    extra=(--unit "$unit")
    echo "run-sample: running $a on $unit" >&2
  else
    echo "run-sample: running $a" >&2
  fi
  "$root/scripts/run-agent.sh" "$a" "$target" ${extra[@]+"${extra[@]}"}
  if ! python3 "$root/scripts/validate_spec.py" "$target/spec" >&2; then
    echo "run-sample: spec is invalid after $a; stopping (copy kept at $target)" >&2
    exit 1
  fi
  git_c add -A
  git_c commit -q --allow-empty -m "sample: $a"
done
