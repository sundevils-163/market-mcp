#!/usr/bin/env bash
# Smoke test the deployed server without credentials. Uses BASE_URL if set (e.g. an existing
# port-forward, http://127.0.0.1:8001), else a temporary port-forward to the Service.
# The server has no unauthenticated endpoint (probes are TCP checks), so the checks are that the
# Service answers and that /mcp refuses a request without auth (401). No credentials are sent.
# For a full check with the server_auth pair, run `make list-tools` against a port-forward.
#   LOCAL_PORT (default 18001) for the temporary port-forward.
# shellcheck source=deploy/scripts/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

PF_PID=""
cleanup() {
  [[ -n "$PF_PID" ]] && kill "$PF_PID" 2>/dev/null
  true
}
trap cleanup EXIT

if [[ -z "${BASE_URL:-}" ]]; then
  LOCAL_PORT="${LOCAL_PORT:-18001}"
  SVC_PORT=$(kubectl -n "$NAMESPACE" get svc "$RELEASE" -o jsonpath='{.spec.ports[0].port}')
  kubectl -n "$NAMESPACE" port-forward "svc/$RELEASE" "$LOCAL_PORT:$SVC_PORT" >/dev/null 2>&1 &
  PF_PID=$!
  for _ in $(seq 1 20); do
    curl -s -o /dev/null -m 2 "http://127.0.0.1:$LOCAL_PORT/" && break
    sleep 0.5
  done
  BASE_URL="http://127.0.0.1:$LOCAL_PORT"
fi
log "smoke testing $BASE_URL"

pass=0; fail=0
result() {  # name, ok(0/1), detail
  if [[ "$2" -eq 0 ]]; then
    printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass+1))
  else
    printf '  \033[31mFAIL\033[0m %s\n       %s\n' "$1" "${3:0:300}"; fail=$((fail+1))
  fi
}
status_check() {  # name, expected-status, curl args...  (never sends credentials)
  local name="$1" expect="$2"; shift 2
  local code ok=1
  code=$(curl -sS -m 30 -o /dev/null -w '%{http_code}' "$@" 2>&1 || true)
  [[ "$code" == "$expect" ]] && ok=0
  result "$name" "$ok" "got $code, want $expect"
}

log "pods"
kubectl -n "$NAMESPACE" get pods -l app.kubernetes.io/instance="$RELEASE"

# An MCP initialize request, as a client would send it, but without the Authorization header.
INIT='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}'
status_check "POST /mcp without auth is 401" 401 -X POST "$BASE_URL/mcp" \
  -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -d "$INIT"
status_check "GET /mcp without auth is 401"  401 "$BASE_URL/mcp"

log "$pass passed, $fail failed"
[[ $fail -eq 0 ]]
