"""Headless render of a cut volume, through the helpers scenes use.

Needs Blender with the Microscopy Nodes extension; skipped otherwise. Catches
changes that break importing, cutting or rendering volumes end to end.
"""

import json
import subprocess
from pathlib import Path

import numpy as np
from blender_utils import BLENDER, BLENDER_SCRIPTS, needs_microscopy_nodes
from PIL import Image
from synthetic import write_ome_zarr

from brainblender.volume import volume_window

pytestmark = needs_microscopy_nodes

# Imports the volume, cuts its front third away, and renders the cut face.
RENDER = """
import sys
from pathlib import Path
from mathutils import Vector
sys.path.insert(0, {scripts!r})
from cut import kept_box, kept_interval, view_direction
from import_volumes import cut_volume, import_volumes
from scene_setup import add_camera, add_light, render, setup_volume_render

extent = {extent!r}
(holder,) = import_volumes(Path({fetch_dir!r}), cache_dir=Path({cache_dir!r}))
interval = kept_interval(extent[0], extent[0] / 3, "AP", "posterior")
cut_volume(holder, "AP", interval)
setup_volume_render(preview=True)
center, radius = kept_box(extent, "AP", interval)
direction = Vector(view_direction("AP", "posterior"))
add_camera(Vector(center), radius, direction, resolution=(320, 320))
add_light(direction)
render(Path({png!r}))
"""


def test_cut_volume_renders_its_interior(tmp_path: Path) -> None:
    """A dark band enclosed in bright tissue shows on the cut face."""
    data = np.full((48, 32, 40), 1, dtype=np.uint16)  # z=AP, y=SI, x=LR
    zz, yy, xx = np.ogrid[:48, :32, :40]
    radius2 = ((zz - 24) / 22) ** 2 + ((yy - 16) / 14) ** 2 + ((xx - 20) / 18) ** 2
    data[radius2 < 1] = 300
    # Dark "white matter" sheet, enclosed in bright tissue: only a cut shows it
    data[(radius2 < 0.6) & (abs(yy - 16) < 3)] = 60
    zarr_path = write_ome_zarr(tmp_path / "template.ome.zarr", data, 0.1, levels=1)
    extent = [n * 0.1 for n in data.shape]
    template = {
        "name": "template",
        "kind": "template",
        "zarr": str(zarr_path),
        "level": "s0",
        "axes": ["z", "y", "x"],
        "voxel_size_mm": [0.1] * 3,
        "extent_mm": extent,
        **volume_window(zarr_path, ["s0"]),
    }
    manifest = {"atlas": "synthetic", "species": "none", "volumes": [template]}
    (tmp_path / "volumes.json").write_text(json.dumps(manifest))
    png = tmp_path / "render.png"
    script = RENDER.format(
        scripts=str(BLENDER_SCRIPTS),
        extent=extent,
        fetch_dir=str(tmp_path),
        cache_dir=str(tmp_path / "cache"),
        png=str(png),
    )

    subprocess.run(
        [BLENDER, "-b", "--python-exit-code", "1", "--python-expr", script],
        check=True,
        timeout=300,
    )

    pixels = np.asarray(Image.open(png).convert("L"), dtype=float) / 255
    background = np.median(pixels[:5, :5])
    brain = pixels > background + 0.05
    assert brain.mean() > 0.02  # something rendered
    # The band, below the contrast window, renders darker than the background.
    # Within the brain's outline, the uncut surface has almost no such pixels.
    outline = np.zeros_like(brain)
    for row in np.flatnonzero(brain.any(axis=1)):
        cols = np.flatnonzero(brain[row])
        outline[row, cols[0] : cols[-1] + 1] = True
    band = outline & (pixels < background - 0.05)
    assert band.sum() > 0.02 * outline.sum()
