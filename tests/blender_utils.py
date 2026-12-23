"""Locate Blender for the headless Blender tests, and skip them without it."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

BLENDER = os.environ.get("BLENDER", "blender")
BLENDER_SCRIPTS = Path(__file__).parents[1] / "brainblender" / "blender"


def _has_microscopy_nodes() -> bool:
    if shutil.which(BLENDER) is None:
        return False
    probe = (
        "import bpy, sys; "
        "sys.exit(0 if hasattr(bpy.types.Scene, 'MiN_input_file') else 3)"
    )
    result = subprocess.run(
        [BLENDER, "-b", "--python-expr", probe], capture_output=True, check=False
    )
    return result.returncode == 0


needs_blender = pytest.mark.skipif(
    shutil.which(BLENDER) is None, reason="needs Blender"
)
needs_microscopy_nodes = pytest.mark.skipif(
    not _has_microscopy_nodes(), reason="needs Blender with Microscopy Nodes"
)
