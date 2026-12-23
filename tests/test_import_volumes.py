"""Headless Blender test of import_volumes on synthetic OME-Zarrs.

Needs Blender with the Microscopy Nodes extension; skipped otherwise. Catches
Microscopy Nodes changes that break loading, placement or the look.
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

from brainblender.blender.cut import Axis, cut_position_mm, kept_box, kept_interval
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
BLOB_VALUE = 1000
# Halfway between background (0) and the blob (about 1, normalized)
BLOB_THRESHOLD = 0.5
# Different per volume, so one volume's look applied to another shows
LOOKS = {"template": ([0.2, 0.7], 0.1), "ref": ([0.3, 0.8], 0.15)}

# Reports, per holder: its name, the world position of its first voxel, the
# world bounds of its slice cube (which spans the volume's extent), the
# world bounds of the blob, meshed from the loaded volume by Volume to Mesh,
# the blob's intensity as Microscopy Nodes normalizes it, and the positions
# of the contrast and opacity ramps.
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
    importer = volume.modifiers["[Microscopy Nodes volume]"].node_group.nodes[
        "IMPORT_ch_id0"
    ].inputs
    lo, hi, original_max = (
        importer[k].default_value
        for k in ("VDB Minimum", "VDB Maximum", "Original Maximum")
    )
    nodes = volume.material_slots[0].material.node_tree.nodes
    ramp = lambda name: [e.position for e in nodes[name].color_ramp.elements]
    report.append({{
        "name": holder.name,
        "first_voxel": list(volume.matrix_world @ Vector((0, 0, 0))),
        "bounds": bounds([cube.matrix_world @ Vector(c) for c in cube.bound_box]),
        "blob": bounds([blob.matrix_world @ v.co for v in meshed.vertices]),
        "blob_normalized": (
            ({blob_value} / original_max - lo) / (hi + 1 / original_max - lo)
        ),
        "contrast": ramp("[contrast_limits_ch_id0]"),
        "alpha": ramp("[alpha_limits_ch_id0]"),
    }})
Path({out!r}).write_text(json.dumps(report))
"""


def _entry(name: str, kind: str, zarr_path: Path) -> dict:
    entry = {
        "name": name,
        "kind": kind,
        "zarr": str(zarr_path),
        "level": "s0",
        "axes": ["z", "y", "x"],
        "voxel_size_mm": [VOXEL_UM / 1000] * 3,
        "extent_mm": [n * VOXEL_UM / 1000 for n in SHAPE],
    }
    if name in LOOKS:
        entry["window"], entry["floor"] = LOOKS[name]
    return entry


# Imports the volumes, cuts them, and reports, per cut volume: the world
# bounds of its slice cube, and whether its shader slices by that cube.
CUT_REPORT = """
import json, sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0, {scripts!r})
from import_volumes import cut_volume, import_volumes

fetch_dir, cache_dir = Path({fetch_dir!r}), Path({cache_dir!r})
holders = {{h.name: h for h in import_volumes(fetch_dir, cache_dir=cache_dir)}}
for name, axis, interval in {cuts!r}:
    cut_volume(holders[name], axis, interval)
bpy.context.view_layer.update()

report = {{}}
for name in {{name for name, _, _ in {cuts!r}}}:
    holder = holders[name]
    cube = next(c for c in holder.children if c.name.startswith("slice cube"))
    volume = next(c for c in holder.children if c.type == "VOLUME")
    nodes = volume.material_slots[0].material.node_tree.nodes
    slicer = nodes["[Microscopy Nodes Slice Cube Coordinates]"].object
    corners = [cube.matrix_world @ Vector(c) for c in cube.bound_box]
    report[name] = {{
        "bounds": [[min(p[i] for p in corners), max(p[i] for p in corners)]
                   for i in range(3)],
        "own_cube": slicer == cube,
    }}
Path({out!r}).write_text(json.dumps(report))
"""


def _write_fetch_dir(tmp_path: Path) -> Path:
    """Write a template, an annotation and a reference, all of the blob volume."""
    data = np.zeros(SHAPE, dtype=np.uint16)
    data[BLOB] = BLOB_VALUE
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
    return fetch_dir


def _blob_like_a_mesh() -> np.ndarray:
    """World bounds of the blob as a BrainGlobe mesh, through `mesh.normalize`.

    Like marching cubes on the blob's voxels, the box lies halfway between
    voxel centres: half a voxel outside the outer ones.
    """
    lo = [(s.start - 0.5) * VOXEL_UM for s in BLOB]
    hi = [(s.stop - 0.5) * VOXEL_UM for s in BLOB]
    box = trimesh.creation.box(bounds=[lo, hi])
    return normalize(box, (VOXEL_UM,) * 3, SHAPE).bounds


def test_import_volumes_places_and_shades_volumes(tmp_path: Path) -> None:
    """Intensity volumes land in mesh space with their look; annotations skipped.

    Each volume must span ± half its extent along X (LR), Y (AP) and Z (SI),
    with its first voxel (the right, superior, anterior corner) at +X, +Y, +Z,
    and its blob where `mesh.normalize` puts the same voxels. With
    `test_normalize_maps_asr_to_mesh_space`, this catches a flip in either.

    Its window and floor must reach the shader, and Microscopy Nodes must
    normalize intensities as volumes.json does (value / (max + 1)), even with
    no intensities between background and the blob.
    """
    fetch_dir = _write_fetch_dir(tmp_path)
    out = tmp_path / "report.json"
    script = REPORT.format(
        scripts=str(BLENDER_SCRIPTS),
        fetch_dir=str(fetch_dir),
        cache_dir=str(tmp_path / "cache"),
        out=str(out),
        threshold=BLOB_THRESHOLD,
        blob_value=BLOB_VALUE,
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
        # Within a few intensity units of value / (max + 1)
        assert r["blob_normalized"] == pytest.approx(
            BLOB_VALUE / (BLOB_VALUE + 1), abs=3 / BLOB_VALUE
        )
        window, floor = LOOKS[r["name"]]
        assert r["contrast"] == pytest.approx(window)
        assert r["alpha"][0] == pytest.approx(floor)
    assert list((tmp_path / "cache").rglob("*.vdb"))


def test_import_volumes_rejects_unequal_xy_spacing(tmp_path: Path) -> None:
    """Volumes Microscopy Nodes would stretch are rejected before any loading."""
    entry = _entry("template", "template", tmp_path / "missing.ome.zarr")
    entry["voxel_size_mm"] = [0.1, 0.2, 0.1]
    manifest = {"atlas": "synthetic", "species": "none", "volumes": [entry]}
    (tmp_path / "volumes.json").write_text(json.dumps(manifest))

    result = subprocess.run(
        [BLENDER, "-b", "--python-exit-code", "1"]
        + ["--python", str(BLENDER_SCRIPTS / "import_volumes.py"), "--", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 1
    assert "needs equal y and x voxel sizes, got 0.2 and 0.1 mm" in result.stderr


def test_cut_volume_keeps_the_span_cut_py_computes(tmp_path: Path) -> None:
    """Each volume's slice cube spans the kept box from `cut.kept_box`.

    The template is cut along AP (keeping posterior) and SI (keeping superior),
    the reference along LR (keeping right): every axis, both sides, combined
    cuts, and cuts that stay with their own volume.
    """
    extent = tuple(n * VOXEL_UM / 1000 for n in SHAPE)
    ap, si, lr = extent
    lengths = {"AP": ap, "SI": si, "LR": lr}

    def cut(name: str, axis: Axis, keep: str) -> tuple[str, Axis, tuple]:
        position = cut_position_mm(lengths[axis], fraction=0.3)
        return name, axis, kept_interval(lengths[axis], position, axis, keep)

    cuts = [
        cut("template", "AP", "posterior"),
        cut("template", "SI", "superior"),
        cut("ref", "LR", "right"),
    ]
    out = tmp_path / "report.json"
    script = CUT_REPORT.format(
        scripts=str(BLENDER_SCRIPTS),
        fetch_dir=str(_write_fetch_dir(tmp_path)),
        cache_dir=str(tmp_path / "cache"),
        out=str(out),
        cuts=cuts,
    )

    subprocess.run(
        [BLENDER, "-b", "--python-exit-code", "1", "--python-expr", script],
        check=True,
        timeout=300,
    )

    report = json.loads(out.read_text())
    mesh_index = {"LR": 0, "AP": 1, "SI": 2}
    for name in ("template", "ref"):
        expected = np.array([[-lr, lr], [-ap, ap], [-si, si]]) / 2
        for _, axis, interval in (c for c in cuts if c[0] == name):
            centre, _ = kept_box(extent, axis, interval)
            i = mesh_index[axis]
            half = (interval[1] - interval[0]) / 2
            expected[i] = [centre[i] - half, centre[i] + half]
        assert np.array(report[name]["bounds"]) == pytest.approx(expected, abs=1e-4)
        assert report[name]["own_cube"]
