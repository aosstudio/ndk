#!/usr/bin/env bash
set -euo pipefail

cache_args=()
registry_config="${DOCKER_CONFIG:-$HOME/.docker}/config.json"
if [[ ${ORAS_SETUP_OUTCOME:-} == success && -r $registry_config ]] && oras=$(command -v oras); then
    cache_args=(
        --volume "$oras:/usr/local/bin/oras:ro"
        --volume "$registry_config:/run/download-registry.json:ro"
        --env BUILD_COMMON_DOWNLOAD_REGISTRY_CONFIG=/run/download-registry.json
        --env GITHUB_REPOSITORY
    )
fi

exec docker run --rm --volume "$GITHUB_WORKSPACE:/work" --workdir /work \
    --env NDK_HOST --env NDK_VERSION "${cache_args[@]}" "$@"
