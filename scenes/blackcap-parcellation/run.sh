#!/bin/bash
# Fetch the Eurasian blackcap regions two levels below root and render them.
set -euo pipefail

SCENE_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$SCENE_DIR/../.."

DATA_DIR=${BRAINBLENDER_DATA_DIR:-$HOME/brainblender-data}/scenes/$(basename "$SCENE_DIR")
FETCH_DIR=$DATA_DIR/eurasian_blackcap_25um
RENDER_PNG=$DATA_DIR/renders/parcellation.png

BLENDER=${BLENDER:-blender}
if ! command -v "$BLENDER" >/dev/null; then
    echo "Blender not found: put 'blender' on your PATH or set BLENDER (see README)" >&2
    exit 1
fi

# Regions two levels below root, or the leaf where a branch ends sooner: the leaves of
# `brainblender list-regions eurasian_blackcap_25um --children-of root --depth 2`.
# Deeper levels pick small nuclei that leave holes in their parent regions.
uv run --project "$REPO_ROOT" brainblender fetch-meshes eurasian_blackcap_25um \
    --children-of root \
    --depth 2 \
    --output "$FETCH_DIR"

"$BLENDER" --background \
    --python "$SCENE_DIR/scene.py" \
    -- "$FETCH_DIR" "$RENDER_PNG"
