#!/usr/bin/env bash
set -euo pipefail

repo=$(pwd)
work=$(mktemp -d)
trap 'rm -f "$work/calls" "$work/installed" "$work/tests" "$work/output"; rmdir "$work"' EXIT
export TEST_WORK="$work"

helm() {
  printf '%s\n' "$*" >> "$TEST_WORK/calls"
  case "$1" in
    list)
      if [[ "$BASELINE" != 0 || -f "$TEST_WORK/installed" ]]; then
        printf '[{}]\n'
      else
        printf '[]\n'
      fi
      ;;
    status) printf '{"info":{"status":"deployed"},"version":%s}\n' "$BASELINE" ;;
    get) printf '{"activeSlot":"blue"}\n' ;;
    upgrade) touch "$TEST_WORK/installed" ;;
    test)
      local count=0
      if [[ -f "$TEST_WORK/tests" ]]; then read -r count < "$TEST_WORK/tests"; fi
      count=$((count + 1))
      printf '%s\n' "$count" > "$TEST_WORK/tests"
      if [[ "$count" == "$FAIL_TEST" ]]; then return 1; fi
      ;;
    rollback|uninstall) return 0 ;;
    *) echo "Unexpected mock Helm operation: $*" >&2; return 1 ;;
  esac
}
jq() {
  local data
  data=$(cat)
  case "$*" in
    length)
      if [[ "$data" == '[]' ]]; then echo 0; else echo 1; fi
      ;;
    "-r .info.status") echo deployed ;;
    "-r .version") echo "$BASELINE" ;;
    "-r .activeSlot") echo blue ;;
    *) echo "Unexpected mock jq query: $*" >&2; return 1 ;;
  esac
}
kubectl() {
  printf '%s\n' "${ACCESS_RESPONSE:-no}"
  if [[ "${ACCESS_RESPONSE:-no}" == yes ]]; then return 0; fi
  return 1
}
sleep() { :; }
curl() { printf '{"price":"1000.00","currency":"USD"}\n'; }
python3() {
  if [[ "$1" == scripts/canary_guard.py ]]; then
    echo "canary-guard" >> "$TEST_WORK/calls"
    return "$FAIL_GUARD"
  fi
  cat > /dev/null
}
export -f helm jq kubectl sleep curl python3

run_case() {
  local name="$1" strategy="$2" baseline="$3" fail_test="$4" fail_guard="$5" expected="$6"
  local expected_slot="${7:-green}"
  rm -f "$work/calls" "$work/installed" "$work/tests" "$work/output"
  export BASELINE="$baseline" FAIL_TEST="$fail_test" FAIL_GUARD="$fail_guard"
  export DEPLOY_ENVIRONMENT=dev IMAGE_REPOSITORY=ghcr.io/owner/repo
  IMAGE_DIGEST="sha256:$(printf 'a%.0s' {1..64})"
  export IMAGE_DIGEST
  export RELEASE_STRATEGY="$strategy" MONITORING_ENABLED=true
  export INGRESS_HOST=fixed-income.example.com PROMETHEUS_URL=http://prometheus
  local result=0
  bash "$repo/scripts/deploy.sh" > "$work/output" 2>&1 || result=$?
  if [[ "$result" != "$expected" ]]; then
    cat "$work/output" >&2
    echo "FAIL $name: expected exit $expected, got $result" >&2
    exit 1
  fi
  if [[ "$expected" != 0 ]]; then
    if [[ "$baseline" == 0 ]]; then
      grep -q '^uninstall fixed-income ' "$work/calls"
    else
      grep -q "^rollback fixed-income $baseline " "$work/calls"
    fi
  else
    grep -q -- "--set-string activeSlot=$expected_slot" "$work/calls"
    if grep -q '^rollback ' "$work/calls"; then exit 1; fi
  fi
  if [[ "$fail_guard" != 0 ]]; then
    grep -q '^canary-guard$' "$work/calls"
    if grep -q -- '--set-string activeSlot=green' "$work/calls"; then exit 1; fi
  fi
  echo "PASS $name"
}

run_case rolling-failure rolling 5 1 0 1
run_case preview-failure blue-green 5 1 0 1
run_case post-switch-failure blue-green 5 2 0 1
run_case canary-gate-failure canary 5 0 1 1
run_case first-install-failure rolling 0 1 0 1
run_case blue-green-success blue-green 5 0 0 0
run_case first-install-canary-bootstrap canary 0 0 0 0 blue
for response in yes "API connection failed"; do
  rm -f "$work/calls"
  export ACCESS_RESPONSE="$response"
  if bash "$repo/scripts/deploy.sh" > "$work/output" 2>&1; then
    echo "FAIL unexpected authorization success: $response" >&2
    exit 1
  fi
  [[ ! -f "$work/calls" ]]
  echo "PASS reject authorization result: $response"
done
