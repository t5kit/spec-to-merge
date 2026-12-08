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
# The copy is a git repository with one commit per agent run, so each
# change can be inspected with `git log -p` in the copy. Agent summaries and
# check logs are saved next to it, in "<copy>.out/".
#
# implementer works on the first ready unit (scripts/ready_units.py).
# reviewer runs the review loop like the workflow does: checks, review, and
# on "request-changes" an implementer fix run, up to max_review_rounds.
set -euo pipefail

# Pipeline order. Add agents here as they are implemented.
pipeline=(spec-normalizer issue-planner implementer reviewer)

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
out="$target.out"
mkdir -p "$out"
cp -R "$root/examples/sample-project/." "$target/"
# Start from the spec template, as docs/setup.md tells real users to.
[[ -d "$target/spec" ]] || cp -R "$root/templates/spec" "$target/spec"
rm -rf "$target/spec"
echo "run-sample: sample copied to $target (outputs in $out)" >&2

git_c() {
  git -C "$target" -c user.name=s2m-sample -c user.email=sample@example.com "$@"
}
git -C "$target" init -q
printf '.venv/\n__pycache__/\n.pytest_cache/\n*.db\ninstance/\n' > "$target/.gitignore"
git_c add -A
git_c commit -q -m "sample: initial copy"

# run <agent> <output-name> [run-agent options...]
run() {
  local a="$1" name="$2"; shift 2
  echo "run-sample: running $a${*:+ ($*)}" >&2
  "$root/scripts/run-agent.sh" "$a" "$target" "$@" | tee "$out/$name.md"
  printf '\n---\n\n'
  local cov=""
  [[ "$a" == "issue-planner" ]] && cov="--coverage"
  if ! python3 "$root/scripts/validate_spec.py" "$target/spec" $cov >&2; then
    echo "run-sample: spec is invalid after $a; stopping" >&2
    exit 1
  fi
  git_c add -A
  git_c commit -q --allow-empty -m "sample: $name"
}

verdict_of() { sed -n 's/.*s2m:verdict=\([a-z-]*\).*/\1/p' "$1" | head -1; }

max_rounds="$(python3 -c "import yaml;c=yaml.safe_load(open('$target/.spec-to-merge.yml')) or {};print((c.get('limits') or {}).get('max_review_rounds',3))")"
unit="" base=""

for a in "${agents[@]}"; do
  case "$a" in
    implementer)
      unit="$(python3 "$root/scripts/ready_units.py" "$target/spec" | head -1)"
      [[ -n "$unit" ]] || { echo "run-sample: no ready unit to implement" >&2; exit 1; }
      base="$(git -C "$target" rev-parse HEAD)"
      run implementer implementer --unit "$unit"
      ;;
    reviewer)
      pr_body="$out/implementer.md"
      history=()
      for ((r = 1; r <= max_rounds; r++)); do
        checks="$("$root/scripts/run-checks.sh" "$target" "$out/checks-$r.log")"
        echo "run-sample: checks $checks (log: $out/checks-$r.log)" >&2
        hist_args=()
        for h in ${history[@]+"${history[@]}"}; do hist_args+=(--history "$h"); done
        run reviewer "review-$r" --unit "$unit" --base "$base" \
          --checks "$checks" --round "$r" --pr-body "$pr_body" \
          ${hist_args[@]+"${hist_args[@]}"}
        verdict="$(verdict_of "$out/review-$r.md")"
        echo "run-sample: round $r verdict: ${verdict:-missing}" >&2
        if [[ "$verdict" == "approve" && "$checks" == "passed" ]]; then
          echo "run-sample: approved in round $r" >&2
          break
        fi
        if [[ $r -eq $max_rounds ]]; then
          echo "run-sample: round limit reached; the workflow would apply needs-human" >&2
          break
        fi
        run implementer "fix-$r" --unit "$unit" --review-file "$out/review-$r.md"
        pr_body="$out/fix-$r.md"
        history+=("$out/review-$r.md" "$out/fix-$r.md")
      done
      ;;
    *)
      run "$a" "$a"
      ;;
  esac
done
