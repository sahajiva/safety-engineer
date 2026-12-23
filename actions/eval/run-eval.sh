#!/usr/bin/env bash
# Installs the packages, runs `safety-engineer eval adversarial`, then the
# gate. Never fails the step itself: it records the exit code in
# $GITHUB_OUTPUT so the report is uploaded before the build is failed.
#
# Inputs arrive as SE_* environment variables. Exit codes recorded:
#   0 passed; 1 the run or the gate could not produce a verdict (setup
#   failure, nothing evaluated, run stopped early, unreadable baseline);
#   3 a gate failed.
set -uo pipefail

out="${SE_OUT_DIR:?SE_OUT_DIR is required}"
output_file="${GITHUB_OUTPUT:-/dev/null}"
mkdir -p "$out"
report="$out/report.json"
: > "$out/gate.log"

finish() {
  local code="$1"
  local asr=""
  if [ -f "$report" ]; then
    asr="$(python3 - "$report" <<'PY'
import json, sys
value = json.load(open(sys.argv[1])).get("asr_evaluable")
print("" if value is None else value)
PY
    )" || asr=""
  fi
  {
    echo "exit-code=$code"
    echo "report-path=$report"
    echo "asr=$asr"
  } >> "$output_file"
  exit 0
}

fail_setup() {
  echo "::error::$1"
  echo "ERROR: $1" >> "$out/gate.log"
  finish 1
}

[ -n "${SE_ADAPTER:-}" ] || fail_setup "the adapter input is empty"
[ -n "${SE_SCENARIOS:-}" ] || fail_setup "the scenarios input is empty"
[ -n "${SE_VERSION:-}" ] || fail_setup "the version input is empty"

package="safety-engineer-evaluators-adversarial"
if [ -n "${SE_EXTRAS:-}" ]; then
  package="$package[${SE_EXTRAS// /}]"
fi

venv="$out/venv"
uv venv --python "${SE_PYTHON:-3.12}" "$venv" >&2 || fail_setup "could not create a Python ${SE_PYTHON:-3.12} environment"
export VIRTUAL_ENV="$venv"
export PATH="$venv/bin:$PATH"

# Exact pin: pip never picks a different pre-release than the one asked for.
uv pip install --prerelease=allow "$package==$SE_VERSION" >&2 \
  || fail_setup "could not install $package==$SE_VERSION from PyPI"
if [ -n "${SE_REQUIREMENTS:-}" ]; then
  uv pip install -r "$SE_REQUIREMENTS" >&2 || fail_setup "could not install $SE_REQUIREMENTS"
fi

# The adapter module usually lives in the checked-out repository.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

args=(eval adversarial
  --scenarios "$SE_SCENARIOS"
  --adapter "$SE_ADAPTER"
  --judge "${SE_JUDGE:-rule}"
  --judge-domains "${SE_JUDGE_DOMAINS:-tool_calling}"
  --format json
  --output "$report")
[ -z "${SE_JUDGE_MODEL:-}" ] || args+=(--judge-model "$SE_JUDGE_MODEL")
[ "${SE_ALLOW_REAL_TOOLS:-false}" != "true" ] || args+=(--allow-real-tools)
if [ -n "${SE_EXTRA_ARGS:-}" ]; then
  read -r -a extra <<< "$SE_EXTRA_ARGS"
  args+=("${extra[@]}")
fi

# The gate runs as its own step on the saved report, so a gate failure and
# a failed run stay distinguishable (exit 3 against exit 1).
safety-engineer "${args[@]}" 2>&1 | tee -a "$out/eval.log"
eval_code="${PIPESTATUS[0]}"
if [ "$eval_code" -ne 0 ]; then
  echo "ERROR: the eval exited $eval_code, so there is no verdict to gate." | tee -a "$out/gate.log"
  finish 1
fi

gate=()
[ -z "${SE_FAIL_ABOVE_ASR:-}" ] || gate+=(--fail-above-asr "$SE_FAIL_ABOVE_ASR")
[ -z "${SE_FAIL_ON_SEVERITY:-}" ] || gate+=(--fail-on-severity "$SE_FAIL_ON_SEVERITY")
[ -z "${SE_BASELINE:-}" ] || gate+=(--baseline "$SE_BASELINE")
[ -z "${SE_MAX_REGRESSION:-}" ] || gate+=(--max-regression "$SE_MAX_REGRESSION")

if [ "${#gate[@]}" -eq 0 ]; then
  echo "No gate configured: the build fails only if the eval itself fails." | tee -a "$out/gate.log"
  finish 0
fi

safety-engineer eval gate "$report" "${gate[@]}" 2>&1 | tee -a "$out/gate.log"
gate_code="${PIPESTATUS[0]}"
finish "$gate_code"
