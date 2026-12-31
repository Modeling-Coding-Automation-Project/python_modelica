#!/bin/bash
set -eu

dir="$(cd "$(dirname "$0")" && pwd)"
override="$dir/docker-compose.generated.yml"
image="ubuntu:26.04"

# Do not mistake Docker or image download failures for an absent GPU.
docker info > /dev/null
if ! docker image inspect "$image" > /dev/null 2>&1; then
    docker pull "$image"
fi

probe_log="$(mktemp)"
generated="$(mktemp "$dir/.docker-compose.generated.XXXXXX")"
trap 'rm -f "$probe_log" "$generated"' EXIT

if docker run --rm --pull=never --gpus 1 \
    -e NVIDIA_DRIVER_CAPABILITIES=compute,utility,video "$image" \
    sh -c 'if command -v nvidia-smi >/dev/null 2>&1; then exec nvidia-smi; else exec /usr/lib/wsl/lib/nvidia-smi; fi' \
    > "$probe_log" 2>&1; then
    echo "Dev Container: NVIDIA GPU is accessible; enabling GPU support."
    cp "$dir/../docker/docker-compose.nvidia.yml" "$generated"
else
    echo "Dev Container: NVIDIA GPU probe failed; using CPU mode. Probe output:" >&2
    cat "$probe_log" >&2
    printf 'services:\n  python_modelica_env: {}\n' > "$generated"
fi

mv -f "$generated" "$override"
