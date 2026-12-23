#!/bin/bash
# Fetch the Allen mouse template and render it with the front third cut away.
# LEVEL picks the pyramid level (default 2 = 50 um); PREVIEW=1 renders fast.
set -euo pipefail

SCENE_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$SCENE_DIR/../.."

DATA_DIR=${BRAINBLENDER_DATA_DIR:-$HOME/brainblender-data}/scenes/$(basename "$SCENE_DIR")
FETCH_DIR=$DATA_DIR/allen_mouse_50um
RENDER_PNG=$DATA_DIR/renders/template-cut.png
LEVEL=${LEVEL:-2}

BLENDER=${BLENDER:-blender}
if ! command -v "$BLENDER" >/dev/null; then
    echo "Blender not found: put 'blender' on your PATH or set BLENDER (see README)" >&2
    exit 1
fi

uv run --project "$REPO_ROOT" brainblender fetch-volumes allen_mouse_50um \
    --volumes template \
    --level "$LEVEL" \
    --output "$FETCH_DIR"

"$BLENDER" --background --python-exit-code 1 \
    --python "$SCENE_DIR/scene.py" \
    -- "$FETCH_DIR" "$RENDER_PNG"
