"""Import brainblender meshes into Blender.

Run with: blender --python import_meshes.py -- <fetch_dir>
"""

import json
import math
import sys
from pathlib import Path

import bpy

# Edges between faces meeting at a steeper angle stay sharp under smooth shading.
SHARP_EDGE_ANGLE = math.radians(30)


def create_material(name: str, color_rgb: list[int]) -> bpy.types.Material:
    """Create a Blender material with the given RGB color."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    r, g, b = [c / 255.0 for c in color_rgb]
    bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
    return mat


def clear_default_scene() -> None:
    """Remove all default objects (Cube, Camera, Light) from the scene."""
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()


def frame_viewport() -> None:
    """Frame all objects in the 3D viewport."""
    bpy.ops.object.select_all(action="SELECT")
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            region = next(r for r in area.regions if r.type == "WINDOW")
            with bpy.context.temp_override(area=area, region=region):
                bpy.ops.view3d.view_selected()
            break


def import_meshes(fetch_dir: Path, clear: bool = True) -> list[bpy.types.Object]:
    """Import all meshes listed in a fetch folder's meshes.json.

    The folder is written by `brainblender fetch-meshes`. Pass clear=False to
    keep existing objects, e.g. when combining several folders.
    """
    manifest_path = fetch_dir / "meshes.json"
    with manifest_path.open() as f:
        manifest = json.load(f)

    if clear:
        clear_default_scene()

    atlas_name = manifest["atlas"]
    collection = bpy.data.collections.new(atlas_name)
    bpy.context.scene.collection.children.link(collection)

    for region in manifest["regions"]:
        ply_path = fetch_dir / region["file"]
        bpy.ops.wm.ply_import(filepath=str(ply_path))

        obj = bpy.context.active_object
        obj.name = region["acronym"]
        # Smooth shading hides the facets, except across genuinely sharp edges
        obj.data.shade_smooth()
        obj.data.set_sharp_from_angle(angle=SHARP_EDGE_ANGLE)

        mat = create_material(region["acronym"], region["color_rgb"])
        obj.data.materials.clear()
        obj.data.materials.append(mat)

        for col in obj.users_collection:
            col.objects.unlink(obj)
        collection.objects.link(obj)

    frame_viewport()
    print(f"Imported {len(manifest['regions'])} regions from '{atlas_name}'")
    return list(collection.objects)


if __name__ == "__main__":
    argv = sys.argv
    # Blender passes everything after '--' as script args
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []

    if not script_args:
        print("Usage: blender --python import_meshes.py -- <fetch_dir>")
        sys.exit(1)

    fetch_dir = Path(script_args[0])
    if not (fetch_dir / "meshes.json").exists():
        print(f"Error: No meshes.json found in {fetch_dir}")
        sys.exit(1)

    import_meshes(fetch_dir)
