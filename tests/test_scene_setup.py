"""Headless Blender tests of the shared scene helpers.

Needs Blender; skipped otherwise. Catches Blender API changes that break them.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

BLENDER = os.environ.get("BLENDER", "blender")
BLENDER_SCRIPTS = Path(__file__).parents[1] / "brainblender" / "blender"

pytestmark = pytest.mark.skipif(shutil.which(BLENDER) is None, reason="needs Blender")

# Sets up volume rendering in a scene without a world, and reports the settings.
REPORT = """
import json, sys
from pathlib import Path
import bpy
sys.path.insert(0, {scripts!r})
from scene_setup import setup_volume_render

scene = bpy.context.scene
scene.world = None
setup_volume_render(preview={preview!r})
background = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
Path({out!r}).write_text(json.dumps({{
    "engine": scene.render.engine,
    "background": list(background.inputs["Color"].default_value),
    "view_transform": scene.view_settings.view_transform,
    "volume_step_rate": scene.cycles.volume_step_rate,
    "resolution_percentage": scene.render.resolution_percentage,
    "samples": scene.cycles.samples,
}}))
"""


@pytest.mark.parametrize(
    ("preview", "percentage", "samples"), [(False, 100, 128), (True, 50, 16)]
)
def test_setup_volume_render(
    tmp_path: Path, preview: bool, percentage: int, samples: int
) -> None:
    """Cycles on a dark background, at full or preview quality."""
    out = tmp_path / "report.json"
    script = REPORT.format(scripts=str(BLENDER_SCRIPTS), preview=preview, out=str(out))

    subprocess.run(
        [BLENDER, "-b", "--factory-startup", "--python-exit-code", "1"]
        + ["--python-expr", script],
        check=True,
        timeout=120,
    )

    report = json.loads(out.read_text())
    assert report["engine"] == "CYCLES"
    assert report["background"] == pytest.approx([0.02, 0.02, 0.02, 1.0])
    assert report["view_transform"] == "Standard"
    assert report["volume_step_rate"] == 1.0
    assert report["resolution_percentage"] == percentage
    assert report["samples"] == samples
