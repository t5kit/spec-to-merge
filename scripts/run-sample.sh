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
#
# conflict runs after spec-normalizer and issue-planner. It implements two
# units that are ready at the same time, each from the same commit (first
# implementing single ready units until two are ready together), merges the
# first into the second like s2m-resolve.yml does, and runs the implementer
# in conflict mode if the merge conflicts. It then checks for leftover
# markers and runs the checks.
#
# recheck runs after spec-normalizer and issue-planner. It uses the
# fictional inbox edits in the sample's changes.yml: it merges the unit of the
# "merged" change (and what it depends on), implements the unit of the "open"
# change on a branch (an open PR), edits the inbox, runs spec-normalizer,
# then issue-planner with the merged unit to recheck (expect a follow-up
# unit, which is implemented), and finally the implementer in recheck mode
# on the open branch.
#
# answer-ingest runs after spec-normalizer and issue-planner. It answers
# questions with the fictional comments in the sample's answers.yml, one run
# per answer on the same copy, and reports each result against `expect`.
set -euo pipefail

# Pipeline order. Add agents here as they are implemented.
pipeline=(spec-normalizer issue-planner implementer reviewer)

root="$(cd "$(dirname "$0")/.." && pwd -P)"
last="${1:-${pipeline[${#pipeline[@]}-1]}}"

agents=()
if [[ "$last" == "answer-ingest" || "$last" == "conflict" || "$last" == "recheck" ]]; then
  agents=(spec-normalizer issue-planner "$last")
else
  for a in "${pipeline[@]}"; do
    agents+=("$a")
    [[ "$a" == "$last" ]] && break
  done
fi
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
    conflict)
      done_units=""
      pair=()
      for _ in 1 2 3 4; do
        ready=()
        while IFS= read -r u; do ready+=("$u"); done \
          < <(python3 "$root/scripts/ready_units.py" "$target/spec" --done "$done_units")
        if [[ ${#ready[@]} -ge 2 ]]; then pair=("${ready[0]}" "${ready[1]}"); break; fi
        [[ ${#ready[@]} -eq 1 ]] || { echo "run-sample: no ready unit" >&2; exit 1; }
        run implementer "implementer-${ready[0]}" --unit "${ready[0]}"
        done_units="${done_units:+$done_units,}${ready[0]}"
      done
      [[ ${#pair[@]} -eq 2 ]] || { echo "run-sample: never had two ready units at once" >&2; exit 1; }
      start="$(git -C "$target" rev-parse HEAD)"
      git_c switch -q -c unit-a
      run implementer "implementer-${pair[0]}" --unit "${pair[0]}"
      git_c switch -q -c unit-b "$start"
      run implementer "implementer-${pair[1]}" --unit "${pair[1]}"
      echo "run-sample: merging ${pair[0]} (unit-a) into ${pair[1]} (unit-b)" >&2
      if git_c merge -q --no-edit unit-a; then
        echo "run-sample: the merge was clean; conflict mode not needed" >&2
      else
        git -C "$target" diff --name-only --diff-filter=U > "$out/conflicts.txt"
        cp "$out/conflicts.txt" "$out/conflicts-note.md"
        {
          echo "Commits merged in:"
          git -C "$target" log --oneline "HEAD..unit-a"
          echo
          echo "Files changed on the default branch since this branch started:"
          git -C "$target" diff --stat "$start" unit-a
        } > "$out/merged-in.md"
        git_c add -A
        git_c commit -q --no-edit
        run implementer conflict --unit "${pair[1]}" \
          --conflicts "$out/conflicts-note.md" --merged-in "$out/merged-in.md"
        result="$(sed -n 's/.*s2m:result=\([a-z]*\).*/\1/p' "$out/conflict.md" | head -1)"
        left=""
        while IFS= read -r f; do
          [[ -f "$target/$f" ]] && grep -qE '^(<<<<<<<|>>>>>>>)( |$)' "$target/$f" && left="$left $f"
        done < "$out/conflicts.txt"
        echo "run-sample: conflict mode result ${result:-missing}; markers left:${left:- none}" >&2
      fi
      checks="$("$root/scripts/run-checks.sh" "$target" "$out/checks-conflict.log")"
      echo "run-sample: checks $checks (log: $out/checks-conflict.log)" >&2
      ;;
    recheck)
      py="$root/scripts"
      read -r merged_unit open_unit < <(python3 - "$target" <<'PY'
import glob, os, re, sys, yaml
t = sys.argv[1]
changes = yaml.safe_load(open(os.path.join(t, "changes.yml")))["changes"]
units = [u for u in yaml.safe_load(open(os.path.join(t, "spec/plan.yml")))["units"] if u.get("status") == "planned"]
parents = {u.get("parent") for u in units if u.get("parent")}
out = {}
for ch in changes:
    rid = next((os.path.basename(p)[:-3] for p in sorted(glob.glob(os.path.join(t, "spec/requirements/REQ-*.md")))
                if re.search(ch["requirement"], open(p, encoding="utf-8").read())), None)
    u = next((u for u in units if rid in (u.get("requirements") or []) and u["key"] not in parents), None)
    if not u:
        sys.exit(f"run-sample: no unit covers the requirement matching {ch['requirement']!r}")
    out[ch["role"]] = u["key"]
print(out["merged"], out["open"])
PY
)
      echo "run-sample: merged unit $merged_unit, open unit $open_unit" >&2
      # Everything the two units depend on, plus the merged unit itself.
      need="$(python3 - "$target/spec/plan.yml" "$merged_unit" "$open_unit" <<'PY'
import sys, yaml
units = {u["key"]: u for u in yaml.safe_load(open(sys.argv[1]))["units"]}
need, todo = set(), [sys.argv[2]] + list(units[sys.argv[3]].get("depends_on") or [])
while todo:
    k = todo.pop()
    if k not in need:
        need.add(k)
        todo += units[k].get("depends_on") or []
print(" ".join(sorted(need)))
PY
)"
      done_units=""
      for _ in 1 2 3 4 5 6; do
        next=""
        while IFS= read -r u; do
          [[ " $need " == *" $u "* && ",$done_units," != *",$u,"* ]] && { next="$u"; break; }
        done < <(python3 "$py/ready_units.py" "$target/spec" --done "$done_units")
        [[ -n "$next" ]] || break
        run implementer "implementer-$next" --unit "$next"
        done_units="${done_units:+$done_units,}$next"
      done
      [[ ",$done_units," == *",$merged_unit,"* ]] || { echo "run-sample: could not reach $merged_unit" >&2; exit 1; }
      main_branch="$(git -C "$target" rev-parse --abbrev-ref HEAD)"
      git_c switch -q -c pr-open
      run implementer "implementer-$open_unit" --unit "$open_unit"
      git_c switch -q "$main_branch"

      python3 - "$target" <<'PY'
import os, sys, yaml
t = sys.argv[1]
for ch in yaml.safe_load(open(os.path.join(t, "changes.yml")))["changes"]:
    path = os.path.join(t, ch["file"])
    text = open(path, encoding="utf-8").read()
    if ch["find"] not in text:
        sys.exit(f"run-sample: {ch['find']!r} not found in {ch['file']}")
    open(path, "w", encoding="utf-8").write(text.replace(ch["find"], ch["replace"]))
PY
      git_c commit -q -am "sample: inbox change"
      before="$(git -C "$target" rev-parse HEAD)"
      run spec-normalizer spec-normalizer-2
      changed="$(cd "$target" && python3 -c "import sys; sys.path.insert(0, '$py'); import s2m_github as g; print(','.join(g.changed_requirements('spec', '$before', 'HEAD')))")"
      echo "run-sample: requirements that changed meaning: ${changed:-none}" >&2
      note() {  # note <unit> <until> <file>: the changes for one unit, as the workflow writes them
        (cd "$target" && python3 - "$py" "$1" "$2" "$3" "$before" "$changed" <<'PY'
import sys, yaml
sys.path.insert(0, sys.argv[1])
import s2m_github as g
unit, until, path, before, changed = sys.argv[2:]
u = next(u for u in yaml.safe_load(open("spec/plan.yml"))["units"] if u["key"] == unit)
reqs = sorted(set(changed.split(",")) & set(u.get("requirements") or []))
if not reqs:
    sys.exit(f"run-sample: no changed requirement in {unit}")
open(path, "w").write(f"### {unit} {u['title']}\n\n" + g.render_changes("spec", reqs, before, until))
PY
        )
      }
      note "$merged_unit" HEAD "$out/recheck-planner.md"
      run issue-planner issue-planner-2 --recheck "$out/recheck-planner.md"
      fu="$(python3 -c "import yaml; print(' '.join(u['key'] for u in yaml.safe_load(open('$target/spec/plan.yml'))['units'] if u.get('follow_up_of') == '$merged_unit'))")"
      echo "run-sample: follow-up of $merged_unit: ${fu:-none}" >&2
      for f in $fu; do
        run implementer "implementer-$f" --unit "$f"
        checks="$("$root/scripts/run-checks.sh" "$target" "$out/checks-$f.log")"
        echo "run-sample: follow-up $f checks $checks (log: $out/checks-$f.log)" >&2
      done

      git_c switch -q pr-open
      extra=()
      if ! git_c merge -q --no-edit "$main_branch"; then
        git -C "$target" diff --name-only --diff-filter=U > "$out/recheck-conflicts.txt"
        { echo "Commits merged in:"; git -C "$target" log --oneline "HEAD..$main_branch"; } > "$out/recheck-merged-in.md"
        git_c add -A
        git_c commit -q --no-edit
        extra=(--conflicts "$out/recheck-conflicts.txt" --merged-in "$out/recheck-merged-in.md")
      fi
      note "$open_unit" "$main_branch" "$out/recheck-open.md"
      run implementer recheck --unit "$open_unit" --recheck "$out/recheck-open.md" ${extra[@]+"${extra[@]}"}
      result="$(sed -n 's/.*s2m:result=\([a-z]*\).*/\1/p' "$out/recheck.md" | head -1)"
      checks="$("$root/scripts/run-checks.sh" "$target" "$out/checks-recheck.log")"
      echo "run-sample: recheck mode on $open_unit: result ${result:-missing}, checks $checks${extra[0]:+ (with conflicts)}" >&2
      ;;
    answer-ingest)
      # Write one comment file per answer whose pattern matches an open
      # question: "<index> <Q-id> <expect>" lines in $out/answers.txt.
      python3 - "$target/spec" "$target/answers.yml" "$out" <<'PY'
import glob, os, re, sys, yaml
spec, fixtures, out = sys.argv[1:]
data = yaml.safe_load(open(fixtures)) or {}
taken, lines = set(), []
for i, a in enumerate(data.get("answers") or [], 1):
    for path in sorted(glob.glob(os.path.join(spec, "questions", "Q-*.md"))):
        text = open(path, encoding="utf-8").read()
        q = os.path.basename(path)[:-3]
        question = text.split("## Answer")[0]
        if q in taken or "status: open" not in text or not re.search(a["match"], question, re.I):
            continue
        taken.add(q)
        open(os.path.join(out, f"answer-{i}.comments.md"), "w").write(
            f"--- comment by @{a['login']} at 2026-01-01T00:00:00Z "
            f"(https://example.com/issues/1#comment-{i}) ---\n{a['body']}")
        lines.append(f"{i} {q} {a['expect']}")
        break
    else:
        print(f"run-sample: no open question matches answer {i} ({a['match']})", file=sys.stderr)
open(os.path.join(out, "answers.txt"), "w").write("".join(l + "\n" for l in lines))
PY
      [[ -s "$out/answers.txt" ]] || { echo "run-sample: no question to answer" >&2; exit 1; }
      while read -r i q expect; do
        run answer-ingest "answer-$i" --question "$q" --answers "$out/answer-$i.comments.md"
        result="$(sed -n 's/.*s2m:result=\([a-z]*\).*/\1/p' "$out/answer-$i.md" | head -1)"
        status="$(sed -n 's/^status: *//p' "$target/spec/questions/$q.md" | head -1)"
        if [[ "|$expect|" == *"|${result:-missing}|"* ]]; then verdict=ok; else verdict=UNEXPECTED; fi
        echo "run-sample: answer $i -> $q: result ${result:-missing} (expected $expect), question status $status: $verdict" >&2
      done < "$out/answers.txt"
      ;;
    *)
      run "$a" "$a"
      ;;
  esac
done
