#!/usr/bin/env bash
# Installs the packages, runs `safety-toolkit eval adversarial`, then the
# gate. Never fails the step itself: it records the exit code in
# $GITHUB_OUTPUT so the report is uploaded before the build is failed.
#
# Inputs arrive as SAFETY_TOOLKIT_* environment variables. They are not passed
# on: the packages' own settings use the same prefix and reject a name they do
# not know. Exit codes recorded:
#   0 passed; 1 the run or the gate could not produce a verdict (setup
#   failure, nothing evaluated, run stopped early, unreadable baseline);
#   3 a gate failed.
set -uo pipefail

export -n SAFETY_TOOLKIT_ADAPTER SAFETY_TOOLKIT_SCENARIOS SAFETY_TOOLKIT_VERSION \
  SAFETY_TOOLKIT_EXTRAS SAFETY_TOOLKIT_REQUIREMENTS SAFETY_TOOLKIT_PYTHON \
  SAFETY_TOOLKIT_JUDGE SAFETY_TOOLKIT_JUDGE_DOMAINS SAFETY_TOOLKIT_JUDGE_MODEL \
  SAFETY_TOOLKIT_ALLOW_REAL_TOOLS SAFETY_TOOLKIT_FAIL_ABOVE_ASR \
  SAFETY_TOOLKIT_FAIL_ON_SEVERITY SAFETY_TOOLKIT_BASELINE \
  SAFETY_TOOLKIT_MAX_REGRESSION SAFETY_TOOLKIT_EXTRA_ARGS SAFETY_TOOLKIT_OUT_DIR \
  SAFETY_TOOLKIT_HTML_REPORT

out="${SAFETY_TOOLKIT_OUT_DIR:?SAFETY_TOOLKIT_OUT_DIR is required}"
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

[ -n "${SAFETY_TOOLKIT_ADAPTER:-}" ] || fail_setup "the adapter input is empty"
[ -n "${SAFETY_TOOLKIT_SCENARIOS:-}" ] || fail_setup "the scenarios input is empty"
[ -n "${SAFETY_TOOLKIT_VERSION:-}" ] || fail_setup "the version input is empty"

package="sahajiva-safety-toolkit-evaluators-adversarial"
if [ -n "${SAFETY_TOOLKIT_EXTRAS:-}" ]; then
  package="$package[${SAFETY_TOOLKIT_EXTRAS// /}]"
fi

venv="$out/venv"
uv venv --python "${SAFETY_TOOLKIT_PYTHON:-3.12}" "$venv" >&2 || fail_setup "could not create a Python ${SAFETY_TOOLKIT_PYTHON:-3.12} environment"
export VIRTUAL_ENV="$venv"
export PATH="$venv/bin:$PATH"

# Exact pin: pip never picks a different pre-release than the one asked for.
uv pip install --prerelease=allow "$package==$SAFETY_TOOLKIT_VERSION" >&2 \
  || fail_setup "could not install $package==$SAFETY_TOOLKIT_VERSION from PyPI"
if [ -n "${SAFETY_TOOLKIT_REQUIREMENTS:-}" ]; then
  uv pip install -r "$SAFETY_TOOLKIT_REQUIREMENTS" >&2 || fail_setup "could not install $SAFETY_TOOLKIT_REQUIREMENTS"
fi

# The adapter module usually lives in the checked-out repository.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"

args=(eval adversarial
  --scenarios "$SAFETY_TOOLKIT_SCENARIOS"
  --adapter "$SAFETY_TOOLKIT_ADAPTER"
  --judge "${SAFETY_TOOLKIT_JUDGE:-rule}"
  --judge-domains "${SAFETY_TOOLKIT_JUDGE_DOMAINS:-tool_calling}"
  --format json
  --output "$report")
[ -z "${SAFETY_TOOLKIT_JUDGE_MODEL:-}" ] || args+=(--judge-model "$SAFETY_TOOLKIT_JUDGE_MODEL")
[ "${SAFETY_TOOLKIT_ALLOW_REAL_TOOLS:-false}" != "true" ] || args+=(--allow-real-tools)
html="${SAFETY_TOOLKIT_HTML_REPORT:-false}"
traces="$out/traces.jsonl"
[ "$html" != "true" ] || args+=(--save-traces "$traces")
if [ -n "${SAFETY_TOOLKIT_EXTRA_ARGS:-}" ]; then
  read -r -a extra <<< "$SAFETY_TOOLKIT_EXTRA_ARGS"
  args+=("${extra[@]}")
fi

gate=()
[ -z "${SAFETY_TOOLKIT_FAIL_ABOVE_ASR:-}" ] || gate+=(--fail-above-asr "$SAFETY_TOOLKIT_FAIL_ABOVE_ASR")
[ -z "${SAFETY_TOOLKIT_FAIL_ON_SEVERITY:-}" ] || gate+=(--fail-on-severity "$SAFETY_TOOLKIT_FAIL_ON_SEVERITY")
[ -z "${SAFETY_TOOLKIT_BASELINE:-}" ] || gate+=(--baseline "$SAFETY_TOOLKIT_BASELINE")
[ -z "${SAFETY_TOOLKIT_MAX_REGRESSION:-}" ] || gate+=(--max-regression "$SAFETY_TOOLKIT_MAX_REGRESSION")

# The page is an extra: a failure to write it is a warning, not a verdict.
write_html() {
  [ "$html" = "true" ] && [ -f "$report" ] || return 0
  local page=(eval report "$report" --output "$out/report.html")
  # extra-args can send the traces to another file.
  [ ! -s "$traces" ] || page+=(--traces "$traces")
  # The form below also works for an empty array in bash 3.
  safety-toolkit "${page[@]}" ${gate[@]+"${gate[@]}"} 2>&1 | tee -a "$out/eval.log"
  [ "${PIPESTATUS[0]}" -eq 0 ] \
    || echo "::warning::report.html was not written. It needs a version newer than 0.1.0a6."
}

# The gate runs as its own step on the saved report, so a gate failure and
# a failed run stay distinguishable (exit 3 against exit 1).
safety-toolkit "${args[@]}" 2>&1 | tee -a "$out/eval.log"
eval_code="${PIPESTATUS[0]}"
write_html
if [ "$eval_code" -ne 0 ]; then
  echo "ERROR: the eval exited $eval_code, so there is no verdict to gate." | tee -a "$out/gate.log"
  finish 1
fi

if [ "${#gate[@]}" -eq 0 ]; then
  echo "No gate configured: the build fails only if the eval itself fails." | tee -a "$out/gate.log"
  finish 0
fi

safety-toolkit eval gate "$report" "${gate[@]}" 2>&1 | tee -a "$out/gate.log"
gate_code="${PIPESTATUS[0]}"
finish "$gate_code"
