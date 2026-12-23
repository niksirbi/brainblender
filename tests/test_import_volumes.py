"""Headless Blender test of import_volumes on synthetic OME-Zarrs.

Needs Blender with the Microscopy Nodes extension; skipped otherwise. Catches
Microscopy Nodes changes that break loading or placement.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import trimesh
from synthetic import write_ome_zarr

from brainblender.mesh import normalize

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


pytestmark = pytest.mark.skipif(
    not _has_microscopy_nodes(), reason="needs Blender with Microscopy Nodes"
)

# Atlas-like volume of 40 x 30 x 20 voxels of 0.1 mm (``asr``: z=AP, y=SI, x=LR)
# with an off-centre bright blob near the right, superior, anterior corner.
# Its centre is off-axis and its size differs per axis, so any axis swap or
# flip, left-right included, moves it.
SHAPE = (40, 30, 20)
VOXEL_UM = 100
BLOB = (slice(5, 13), slice(4, 10), slice(2, 6))
# Between background (0) and the blob, after Microscopy Nodes rescales intensities
BLOB_THRESHOLD = 0.05

# Reports, per holder: its name, the world position of its first voxel, the
# world bounds of its slice cube (which spans the volume's extent), and the
# world bounds of the blob, meshed from the loaded volume by Volume to Mesh.
REPORT = """
import json, sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0, {scripts!r})
from import_volumes import import_volumes

def bounds(points):
    return [[min(p[i] for p in points), max(p[i] for p in points)] for i in range(3)]

report = []
for holder in import_volumes(Path({fetch_dir!r}), cache_dir=Path({cache_dir!r})):
    volume = next(c for c in holder.children if c.type == "VOLUME")
    cube = next(c for c in holder.children if c.name.startswith("slice cube"))
    blob = bpy.data.objects.new("blob", bpy.data.meshes.new("blob"))
    bpy.context.scene.collection.objects.link(blob)
    to_mesh = blob.modifiers.new("blob", "VOLUME_TO_MESH")
    to_mesh.object, to_mesh.threshold = volume, {threshold!r}
    to_mesh.grid_name = volume.evaluated_get(
        bpy.context.evaluated_depsgraph_get()
    ).data.grids[0].name
    meshed = blob.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    report.append({{
        "name": holder.name,
        "first_voxel": list(volume.matrix_world @ Vector((0, 0, 0))),
        "bounds": bounds([cube.matrix_world @ Vector(c) for c in cube.bound_box]),
        "blob": bounds([blob.matrix_world @ v.co for v in meshed.vertices]),
    }})
Path({out!r}).write_text(json.dumps(report))
"""


def _entry(name: str, kind: str, zarr_path: Path) -> dict:
    return {
        "name": name,
        "kind": kind,
        "zarr": str(zarr_path),
        "level": "s0",
        "axes": ["z", "y", "x"],
        "extent_mm": [n * VOXEL_UM / 1000 for n in SHAPE],
    }


def _blob_like_a_mesh() -> np.ndarray:
    """World bounds of the blob as a BrainGlobe mesh, through ``mesh.normalize``.

    Like marching cubes on the blob's voxels, the box lies halfway between
    voxel centres: half a voxel outside the outer ones.
    """
    lo = [(s.start - 0.5) * VOXEL_UM for s in BLOB]
    hi = [(s.stop - 0.5) * VOXEL_UM for s in BLOB]
    box = trimesh.creation.box(bounds=[lo, hi])
    return normalize(box, (VOXEL_UM,) * 3, SHAPE).bounds


def test_import_volumes_places_volumes_like_meshes(tmp_path: Path) -> None:
    """Intensity volumes land in mesh space, aligned with meshes; annotations skipped.

    Each volume must span ± half its extent along X (LR), Y (AP) and Z (SI),
    with its first voxel (the right, superior, anterior corner) at +X, +Y, +Z,
    and its blob where ``mesh.normalize`` puts the same voxels. With
    ``test_normalize_maps_asr_to_mesh_space``, this catches a flip in either.
    """
    data = np.zeros(SHAPE, dtype=np.uint16)
    data[BLOB] = 1000
    template = write_ome_zarr(tmp_path / "template.ome.zarr", data, 0.1, levels=1)
    ref = write_ome_zarr(tmp_path / "ref.ome.zarr", data, 0.1, levels=1)
    fetch_dir = tmp_path / "fetch"
    fetch_dir.mkdir()
    manifest = {
        "atlas": "synthetic",
        "species": "none",
        "volumes": [
            _entry("template", "template", template),
            _entry("annotation", "annotation", template),
            _entry("ref", "reference", ref),
        ],
    }
    (fetch_dir / "volumes.json").write_text(json.dumps(manifest))
    out = tmp_path / "report.json"
    script = REPORT.format(
        scripts=str(BLENDER_SCRIPTS),
        fetch_dir=str(fetch_dir),
        cache_dir=str(tmp_path / "cache"),
        out=str(out),
        threshold=BLOB_THRESHOLD,
    )

    subprocess.run(
        [BLENDER, "-b", "--python-exit-code", "1", "--python-expr", script],
        check=True,
        timeout=300,
    )

    report = json.loads(out.read_text())
    assert [r["name"] for r in report] == ["template", "ref"]
    ap, si, lr = (n * VOXEL_UM / 1000 for n in SHAPE)
    expected_blob = _blob_like_a_mesh()
    for r in report:
        assert r["first_voxel"] == pytest.approx([lr / 2, ap / 2, si / 2], abs=1e-4)
        expected = np.array([[-lr, lr], [-ap, ap], [-si, si]]) / 2
        assert np.array(r["bounds"]) == pytest.approx(expected, abs=1e-4)
        # Centres tightly, sizes loosely: the meshed surface moves with the
        # threshold, but symmetrically. Sizes differ by 0.2 mm between axes.
        blob = np.array(r["blob"]).T  # rows: min, max
        assert blob.mean(axis=0) == pytest.approx(expected_blob.mean(axis=0), abs=0.02)
        size = np.ptp(blob, axis=0)
        assert size == pytest.approx(np.ptp(expected_blob, axis=0), abs=0.09)
    assert list((tmp_path / "cache").rglob("*.vdb"))
