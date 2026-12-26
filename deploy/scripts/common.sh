# Shared settings for the deploy scripts. Source this; do not run it.
# shellcheck shell=bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
NAMESPACE="${NAMESPACE:-home-agents}"
RELEASE="${RELEASE:-market-mcp}"
CHART="$REPO_ROOT/deploy/helm/market-mcp"
VALUES_FILE="${VALUES_FILE:-$CHART/values-homelab.yaml}"
# Secret the chart maps with secretKeyRef (values-homelab.yaml). Created by hand; see README.md.
AUTH_SECRET="${AUTH_SECRET:-market-mcp-auth}"

# Image: IMAGE_REGISTRY/IMAGE_NAME:IMAGE_TAG. The homelab pulls public Docker Hub images from the
# junzhutx namespace (same as home-agents); override IMAGE_REGISTRY for another registry.
# IMAGE_TAG defaults to <chart appVersion>-<git sha>, with a timestamp instead of the sha when the
# working tree has uncommitted changes.
IMAGE_REGISTRY="${IMAGE_REGISTRY:-junzhutx}"
IMAGE_NAME="${IMAGE_NAME:-market-mcp}"
if [[ -z "${IMAGE_TAG:-}" ]]; then
  VERSION=$(sed -n 's/^appVersion: *"\{0,1\}\([^"]*\)"\{0,1\} *$/\1/p' "$CHART/Chart.yaml" | head -1)
  if [[ -z "$VERSION" ]]; then
    echo "could not read appVersion from $CHART/Chart.yaml" >&2
    exit 1
  fi
  if git -C "$REPO_ROOT" diff --quiet HEAD -- 2>/dev/null && [[ -z "$(git -C "$REPO_ROOT" status --porcelain 2>/dev/null)" ]]; then
    IMAGE_TAG="${VERSION}-$(git -C "$REPO_ROOT" rev-parse --short HEAD)"
  else
    IMAGE_TAG="${VERSION}-$(date +%Y%m%d%H%M)"
  fi
fi
if [[ -n "$IMAGE_REGISTRY" ]]; then
  IMAGE_REPO="${IMAGE_REGISTRY%/}/$IMAGE_NAME"
else
  IMAGE_REPO="$IMAGE_NAME"
fi
IMAGE="$IMAGE_REPO:$IMAGE_TAG"
PLATFORM="${PLATFORM:-linux/amd64}"

# These are read by the scripts that source this file.
export REPO_ROOT NAMESPACE RELEASE CHART VALUES_FILE AUTH_SECRET IMAGE_REGISTRY IMAGE_NAME \
  IMAGE_TAG IMAGE_REPO IMAGE PLATFORM

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
