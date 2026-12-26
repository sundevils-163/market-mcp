#!/usr/bin/env bash
# Build the container image for the cluster's architecture (PLATFORM, default linux/amd64).
# shellcheck source=deploy/scripts/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

log "building $IMAGE for $PLATFORM"
docker build --platform "$PLATFORM" -f "$REPO_ROOT/Dockerfile" -t "$IMAGE" "$REPO_ROOT"
log "built $IMAGE"
