#!/usr/bin/env bash
# Push the image built by build.sh. Requires IMAGE_REGISTRY.
# shellcheck source=deploy/scripts/common.sh
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if [[ -z "$IMAGE_REGISTRY" ]]; then
  echo "IMAGE_REGISTRY is not set (e.g. IMAGE_REGISTRY=ghcr.io/<user>)" >&2
  exit 1
fi
log "pushing $IMAGE"
docker push "$IMAGE"
