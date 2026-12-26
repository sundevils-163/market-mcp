#!/usr/bin/env bash
# Forward the Service to localhost (for scripts/list-tools.py or an MCP client).
#   LOCAL_PORT (default 8001)
# shellcheck source=deploy/scripts/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

LOCAL_PORT="${LOCAL_PORT:-8001}"
log "forwarding http://127.0.0.1:$LOCAL_PORT/mcp -> svc/$RELEASE:8001 in $NAMESPACE (Ctrl-C to stop)"
kubectl -n "$NAMESPACE" port-forward "svc/$RELEASE" "$LOCAL_PORT:8001"
