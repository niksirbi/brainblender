"""Import brainblender volumes into Blender with Microscopy Nodes.

Run with: blender --python import_volumes.py -- <fetch_dir>

Microscopy Nodes does the OME-Zarr loading; this script relies on the scene
properties and objects it creates, and fails with a clear error if a Microscopy
Nodes update renames them.
"""

import json
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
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


def import_volumes(
    fetch_dir: Path, clear: bool = True, cache_dir: Path | None = None
) -> list[bpy.types.Object]:
    """Import the intensity volumes listed in a fetch folder's volumes.json.

    Annotations are skipped: importing them is not supported yet.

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
        If a volume's axes are not (z, y, x).

    """
    manifest = json.loads((fetch_dir / "volumes.json").read_text())
    if clear:
        clear_default_scene()

    loaded = []
    for volume in manifest["volumes"]:
        name = volume["name"]
        if volume["kind"] == "annotation":
            print(f"Skipping {name}: annotation import is not supported")
            continue
        if volume["axes"] != ["z", "y", "x"]:
            raise ValueError(f"{name}: expected axes z, y, x, got {volume['axes']}")
        holder = load_volume(Path(volume["zarr"]), volume["level"], cache_dir)
        holder.name = name
        loaded.append((holder, volume["extent_mm"]))

    # Microscopy Nodes resets the scale to "auto" when loading into a scene
    # without volumes, and its update callback re-places every holder; so set
    # the scale (1 Blender unit = 1 mm, as for meshes) once all are loaded,
    # then pose them.
    bpy.context.scene.MiN_import_scale = "MILLIMETER_SCALE"
    for holder, extent_mm in loaded:
        pose_like_meshes(holder, extent_mm)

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
