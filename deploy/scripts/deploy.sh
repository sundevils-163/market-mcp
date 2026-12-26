#!/usr/bin/env bash
# Install or upgrade the Helm release and wait for the rollout.
#   NAMESPACE, RELEASE, VALUES_FILE, IMAGE_REGISTRY, IMAGE_TAG override the defaults in common.sh.
#   Extra arguments are passed to helm (e.g. --set networkPolicy.enabled=true).
# The namespace and the Secret (AUTH_SECRET, default market-mcp-auth) must exist already: the
# namespace belongs to the home-agents chart and the Secret is created by hand (README.md).
# shellcheck source=deploy/scripts/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

# Only the Secret's name is checked; its data is never read or printed.
if ! kubectl -n "$NAMESPACE" get secret "$AUTH_SECRET" -o name >/dev/null 2>&1; then
  echo "Secret $AUTH_SECRET not found in namespace $NAMESPACE (or the namespace does not exist)." >&2
  echo "Create it first: see \"Configure the Secret\" in README.md." >&2
  exit 1
fi

log "deploying $IMAGE as release $RELEASE in namespace $NAMESPACE"
helm upgrade --install "$RELEASE" "$CHART" \
  --namespace "$NAMESPACE" \
  -f "$VALUES_FILE" \
  --set image.repository="$IMAGE_REPO" \
  --set image.tag="$IMAGE_TAG" \
  --wait --timeout 5m \
  "$@"

log "rollout status"
kubectl -n "$NAMESPACE" rollout status deployment/"$RELEASE" --timeout=120s
kubectl -n "$NAMESPACE" get pods,svc -l app.kubernetes.io/instance="$RELEASE"
