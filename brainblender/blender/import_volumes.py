"""Import brainblender volumes into Blender with Microscopy Nodes.

Run with: blender --python import_volumes.py -- <fetch_dir>

Microscopy Nodes does the OME-Zarr loading; this script relies on the scene
properties and objects it creates, and fails with a clear error if a Microscopy
Nodes update renames them.
"""

import json
import math
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cut import Axis  # noqa: E402
from import_meshes import clear_default_scene, frame_viewport  # noqa: E402

TESTED_MICROSCOPY_NODES_VERSION = "3.1.3"
_TESTED_NOTE = (
    f"(brainblender is tested with Microscopy Nodes {TESTED_MICROSCOPY_NODES_VERSION})"
)
# In brainglobe-space terms (each letter is the side an axis starts from):
# BrainGlobe's zarrs are "asr" in (z, y, x) order. Microscopy Nodes puts the
# first voxel at its holder's origin, with local (x, y, z) = zarr (x, y, z),
# so its local frame is "rsa". Mesh space is "lpi" (X right, Y anterior,
# Z superior). Both are right-handed, so this is a pure rotation.
_MICROSCOPY_NODES_TO_MESH = Matrix(
    ((-1, 0, 0, 0), (0, 0, -1, 0), (0, -1, 0, 0), (0, 0, 0, 1))
)
# Volume density per Blender unit (1 unit = 1 mm): opaque within about a voxel,
# so a cut face reads as a flat section.
ALPHA_MULTIPLIER = 100.0
# 0 = pure emission (no absorption: glows through and blows out),
# 1 = pure scattering (dim and flat).
EMISSION_SCATTERING = 0.3
# Opacity ramps up from 0 at the floor to
# near-opaque at floor + this (normalized intensity).
EDGE_SOFTNESS = 0.1
# Slice-cube (holder-local, "rsa") axis of each anatomical axis
_LOCAL_INDEX = {"LR": 0, "SI": 1, "AP": 2}


def _require(collection: Any, name: str, kind: str) -> Any:
    """Look up a Microscopy Nodes item by name, failing clearly if it's gone."""
    item = collection.get(name)
    if item is None:
        raise RuntimeError(f"Microscopy Nodes {kind} '{name}' not found {_TESTED_NOTE}")
    return item


def _microscopy_nodes_preferences() -> Any:
    """Return the Microscopy Nodes add-on preferences."""
    for name, addon in bpy.context.preferences.addons.items():
        if name.split(".")[-1] == "microscopynodes":
            return addon.preferences
    raise RuntimeError(f"Microscopy Nodes is not enabled in Blender {_TESTED_NOTE}")


def load_volume(
    zarr_path: Path, level: str, cache_dir: Path | None = None
) -> bpy.types.Object:
    """Load one pyramid level of an OME-Zarr with Microscopy Nodes.

    Parameters
    ----------
    zarr_path
        Local OME-Zarr (the level's data must already be downloaded).
    level
        Path of the pyramid level within the zarr, e.g. ``"s2"``.
    cache_dir
        Where Microscopy Nodes writes its VDB files, for this session.
        By default, the Microscopy Nodes preferences decide.

    Returns
    -------
    bpy.types.Object
        The Microscopy Nodes holder object, parent of the volume.

    Raises
    ------
    RuntimeError
        If Microscopy Nodes is not enabled, finds no such level, or fails to
        load it.

    """
    prefs = _microscopy_nodes_preferences()
    if cache_dir is not None:
        prefs.cache_option = "PATH"
        prefs.cache_path = str(cache_dir)
    scene = bpy.context.scene
    before = set(bpy.data.objects)
    scene.MiN_input_file = str(zarr_path)
    # Match by path: the options can also include rescaled copies of a level
    options = [
        i
        for i, option in enumerate(scene.MiN_array_options)
        if option.path.endswith(f":{level}") and not option.is_rescaled
    ]
    if not options:
        raise RuntimeError(f"Microscopy Nodes found no level {level} in {zarr_path}")
    scene.MiN_selected_array_option = str(options[0])
    scene.MiN_remake = True  # never reuse VDBs from an earlier (maybe empty) load
    scene.MiN_overwrite_background_color = False
    channel = scene.MiN_channelList[0]
    channel.volume, channel.surface, channel.emission = True, False, False
    if bpy.ops.microscopynodes.load_background() != {"FINISHED"}:
        raise RuntimeError(f"Microscopy Nodes failed to load {zarr_path}")
    holder = next(
        (o for o in bpy.data.objects if o not in before and o.parent is None), None
    )
    if holder is None:
        raise RuntimeError(
            f"Microscopy Nodes created no holder object for {zarr_path} {_TESTED_NOTE}"
        )
    for child in holder.children:
        if child.name.startswith("axes"):
            child.hide_render = True
    return holder


def pose_like_meshes(holder: bpy.types.Object, extent_mm: list[float]) -> None:
    """Place a volume in mesh space: mm, centred, X right, Y anterior, Z superior.

    Parameters
    ----------
    holder
        Microscopy Nodes holder object, as returned by `load_volume`.
    extent_mm
        Extent of the volume in the zarr's axis order (z, y, x), as in
        volumes.json.

    """
    ap, si, lr = extent_mm
    scale = Matrix.Diagonal((*holder.scale, 1.0))
    holder.matrix_world = (
        Matrix.Translation((lr / 2, ap / 2, si / 2)) @ _MICROSCOPY_NODES_TO_MESH @ scale
    )


def apply_look(holder: bpy.types.Object, window: list[float], floor: float) -> None:
    """Shade a volume black to white over its contrast window.

    Voxels below the opacity floor are transparent; opacity ramps up over
    `EDGE_SOFTNESS` above it, then stays nearly constant. Cycles samples the
    volume with cubic interpolation.

    Parameters
    ----------
    holder
        Microscopy Nodes holder object, as returned by `load_volume`.
    window
        Contrast window ``[lo, hi]`` in normalized intensity, as in volumes.json.
    floor
        Opacity floor in normalized intensity, as in volumes.json.

    Raises
    ------
    RuntimeError
        If the nodes Microscopy Nodes creates are not found.

    """
    volume = next((c for c in holder.children if c.type == "VOLUME"), None)
    if volume is None:
        raise RuntimeError(f"No volume object under {holder.name} {_TESTED_NOTE}")

    # Set the minimum intensity to 0, so our contrast window and opacity
    # floor apply as expected.
    modifier = _require(volume.modifiers, "[Microscopy Nodes volume]", "modifier")
    importer = _require(modifier.node_group.nodes, "IMPORT_ch_id0", "node")
    _require(importer.inputs, "VDB Minimum", "input").default_value = 0.0

    nodes = volume.material_slots[0].material.node_tree.nodes
    lut = _require(nodes, "[color_lut_ch_id0]", "node").color_ramp.elements
    while len(lut) > 1:
        lut.remove(lut[-1])
    lut[0].position, lut[0].color = 0.0, (0.0, 0.0, 0.0, 1.0)
    lut.new(1.0).color = (1.0, 1.0, 1.0, 1.0)

    contrast = _require(nodes, "[contrast_limits_ch_id0]", "node").color_ramp.elements
    contrast[0].position, contrast[1].position = window
    # Opacity stays below 1: Microscopy Nodes drops voxels whose alpha is exactly 1.
    alpha = _require(nodes, "[alpha_limits_ch_id0]", "node").color_ramp.elements
    while len(alpha) > 2:
        alpha.remove(alpha[-1])
    alpha[0].position, alpha[0].color = floor, (0.0, 0.0, 0.0, 0.0)
    alpha[1].position, alpha[1].color = 1.0, (0.0, 0.0, 0.0, 0.99)
    alpha.new(min(floor + EDGE_SOFTNESS, 0.999)).color = (0.0, 0.0, 0.0, 0.98)

    transparency = _require(nodes, "[volume_alpha_ch_id0]", "node").inputs
    _require(transparency, "Alpha Mode", "input").default_value = "Linear Alpha"
    _require(transparency, "Alpha Multiplier", "input").default_value = ALPHA_MULTIPLIER
    shading = _require(nodes, "[microscopy_shading_ch_id0]", "node").inputs
    _require(
        shading, "Emission / Scattering", "input"
    ).default_value = EMISSION_SCATTERING
    # Linear interpolation shows each voxel layer at the brain's edge as a
    # contour ring; cubic smooths them out, at about 1.5x the render time.
    volume.material_slots[0].material.cycles.volume_interpolation = "CUBIC"


def cut_volume(
    holder: bpy.types.Object, axis: Axis, interval: tuple[float, float]
) -> None:
    """Hide the part of a volume outside a span along one axis.

    Microscopy Nodes only draws the part of a volume inside its slice cube.
    This moves and resizes the cube along `axis` to cover just `interval`.
    It leaves the other axes as they are, so successive calls along different
    axes add up.

    Parameters
    ----------
    holder
        Microscopy Nodes holder object, as returned by `load_volume`.
    axis
        Anatomical axis of the cut. One of ``"AP"``, ``"SI"``, ``"LR"``.
    interval
        ``(start, end)`` of the part to keep along `axis`, in mm from its
        anterior, superior or right end, e.g. as returned by
        `cut.kept_interval`.

    Raises
    ------
    RuntimeError
        If the holder has no slice cube.

    """
    cube = next((c for c in holder.children if c.name.startswith("slice cube")), None)
    if cube is None:
        raise RuntimeError(f"No slice cube under {holder.name} {_TESTED_NOTE}")
    # The cube's mesh spans -1..1, and its local origin is the volume's
    # right, superior, anterior corner, where kept spans are measured from.
    i = _LOCAL_INDEX[axis]
    lo, hi = interval
    cube.location[i] = (lo + hi) / 2
    cube.scale[i] = (hi - lo) / 2


def _check_importable(volume: dict[str, Any]) -> None:
    """Raise ValueError if Microscopy Nodes can't load a volume as described."""
    name = volume["name"]
    if volume["axes"] != ["z", "y", "x"]:
        raise ValueError(f"{name}: expected axes z, y, x, got {volume['axes']}")
    # Microscopy Nodes has a single xy voxel size, taken from x
    _, y, x = volume["voxel_size_mm"]
    if not math.isclose(y, x, rel_tol=1e-6):
        raise ValueError(
            f"{name}: Microscopy Nodes needs equal y and x voxel sizes, "
            f"got {y} and {x} mm"
        )


def import_volumes(
    fetch_dir: Path, clear: bool = True, cache_dir: Path | None = None
) -> list[bpy.types.Object]:
    """Import the intensity volumes listed in a fetch folder's volumes.json.

    Each is placed like the meshes and shaded over its contrast window (see
    `apply_look`). Annotations are skipped: importing them is not supported yet.

    Parameters
    ----------
    fetch_dir
        Folder written by ``brainblender fetch-volumes``.
    clear
        Whether to delete all objects in the scene first. Pass False to keep
        existing objects, e.g. meshes imported first.
    cache_dir
        Where Microscopy Nodes writes its VDB files, as in `load_volume`.

    Returns
    -------
    list[bpy.types.Object]
        One Microscopy Nodes holder per volume, named after it.

    Raises
    ------
    ValueError
        If a volume's axes are not (z, y, x), or its y and x voxel sizes
        differ. Nothing is cleared or loaded then.

    """
    manifest = json.loads((fetch_dir / "volumes.json").read_text())
    volumes = []
    for volume in manifest["volumes"]:
        if volume["kind"] == "annotation":
            print(f"Skipping {volume['name']}: annotation import is not supported")
            continue
        _check_importable(volume)
        volumes.append(volume)
    if clear:
        clear_default_scene()

    loaded = []
    for volume in volumes:
        holder = load_volume(Path(volume["zarr"]), volume["level"], cache_dir)
        holder.name = volume["name"]
        loaded.append((holder, volume))

    # Microscopy Nodes resets the scale to "auto" when loading into a scene
    # without volumes, and its update callback re-places every holder; so set
    # the scale (1 Blender unit = 1 mm, as for meshes) once all are loaded,
    # then pose them.
    bpy.context.scene.MiN_import_scale = "MILLIMETER_SCALE"
    for holder, volume in loaded:
        pose_like_meshes(holder, volume["extent_mm"])
        apply_look(holder, volume["window"], volume["floor"])

    frame_viewport()
    print(f"Imported {len(loaded)} volumes from '{manifest['atlas']}'")
    return [holder for holder, _ in loaded]


if __name__ == "__main__":
    argv = sys.argv
    # Blender passes everything after '--' as script args
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []

    if not script_args:
        print("Usage: blender --python import_volumes.py -- <fetch_dir>")
        sys.exit(1)

    fetch_dir = Path(script_args[0])
    if not (fetch_dir / "volumes.json").exists():
        print(f"Error: No volumes.json found in {fetch_dir}")
        sys.exit(1)

    import_volumes(fetch_dir)
