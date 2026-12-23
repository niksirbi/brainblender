"""Allen mouse template, front third cut away along the anterior-posterior axis.

The camera looks obliquely at the coronal cut face from anterior-superior-right.

Run with: blender --background --python scene.py -- <fetch_dir> <output_png>
Set PREVIEW=1 for a fast, low-quality render.
"""

import json
import os
import sys
from pathlib import Path

from mathutils import Vector

# Blender helpers aren't installed in Blender's Python, so load them from the repo.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "brainblender/blender"))

from cut import (  # noqa: E402
    Axis,
    axis_extent,
    cut_position_mm,
    default_keep,
    kept_box,
    kept_interval,
    view_direction,
)
from import_volumes import cut_volume, import_volumes  # noqa: E402
from scene_setup import (  # noqa: E402
    add_camera,
    add_light,
    render,
    scene_args,
    setup_volume_render,
)

# Axis the cut plane is perpendicular to:
# - "AP" (anterior-posterior) gives a coronal cut,
# - "SI" (superior-inferior) a horizontal one,
# - "LR" (left-right) a sagittal one.
CUT_AXIS: Axis = "AP"
# Where the plane cuts, measured from the anterior, superior or right end of
# the volume along CUT_AXIS: as a fraction of the volume's extent, or in mm.
CUT_FRACTION = 1 / 3
CUT_MM = None  # Takes precedence over CUT_FRACTION if not None.
# Which side stays visible, e.g. "posterior" or "anterior" for an AP cut.
# By default (None), the far side is kept (posterior, inferior or left).
KEEP = None
# Direction from the brain to the camera, in mesh space (X right, Y anterior,
# Z superior), e.g. (1, 1, 1) for anterior-superior-right. None places the
# camera on the removed side, looking obliquely at the cut face.
VIEW_DIRECTION = None

if __name__ == "__main__":
    fetch_dir, output_png = scene_args()
    manifest = json.loads((fetch_dir / "volumes.json").read_text())
    template = next(v for v in manifest["volumes"] if v["name"] == "template")
    extent = tuple(template["extent_mm"])

    # Microscopy Nodes' VDB files are kept with the scene, next to renders/
    holders = import_volumes(fetch_dir, cache_dir=output_png.parents[1] / "cache")
    holder = next(h for h in holders if h.name == "template")

    keep = KEEP or default_keep(CUT_AXIS)
    length = axis_extent(extent, CUT_AXIS)
    interval = kept_interval(
        length, cut_position_mm(length, CUT_FRACTION, CUT_MM), CUT_AXIS, keep
    )
    cut_volume(holder, CUT_AXIS, interval)

    center, radius = kept_box(extent, CUT_AXIS, interval)
    direction = Vector(VIEW_DIRECTION or view_direction(CUT_AXIS, keep))
    setup_volume_render(preview=os.environ.get("PREVIEW") == "1")
    add_camera(Vector(center), radius, direction)
    add_light(direction)
    render(output_png)
