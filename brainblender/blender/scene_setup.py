"""Shared helpers for scene scripts that run inside Blender (bpy + stdlib only)."""

import sys
from pathlib import Path

import bpy
from mathutils import Vector

# Anatomical directions in Blender space, as produced by brainblender.mesh.normalize.
RIGHT = Vector((1, 0, 0))
ANTERIOR = Vector((0, 1, 0))
SUPERIOR = Vector((0, 0, 1))

# Near-black, so the volume stands out without blending into the background
VOLUME_BACKGROUND = (0.02, 0.02, 0.02, 1.0)


def script_args() -> list[str]:
    """Return the args Blender passes to the script after ``--``.

    Returns
    -------
    list[str]
        The script args, or an empty list if there are none.

    """
    argv = sys.argv
    return argv[argv.index("--") + 1 :] if "--" in argv else []


def scene_args() -> tuple[Path, Path]:
    """Return the fetch folder and output PNG path from the script args.

    Exits with a usage message unless there are exactly two args.

    Returns
    -------
    tuple[Path, Path]
        ``(fetch_dir, output_png)``.

    """
    args = script_args()
    if len(args) != 2:
        print(
            "Usage: blender --background --python <scene.py> -- "
            "<fetch_dir> <output_png>"
        )
        sys.exit(1)
    return Path(args[0]), Path(args[1])


def _is_rendered_mesh(obj: bpy.types.Object) -> bool:
    return obj.type == "MESH" and not obj.hide_render


def scene_bounds() -> tuple[Vector, float]:
    """Return the center and bounding-sphere radius of all rendered mesh objects.

    Returns
    -------
    tuple[Vector, float]
        ``(center, radius)`` of the sphere around the meshes' bounding box.

    """
    corners = [
        obj.matrix_world @ Vector(corner)
        for obj in bpy.context.scene.objects
        if _is_rendered_mesh(obj)
        for corner in obj.bound_box
    ]
    lo = Vector(min(c[i] for c in corners) for i in range(3))
    hi = Vector(max(c[i] for c in corners) for i in range(3))
    return (lo + hi) / 2, (hi - lo).length / 2


def add_camera(
    target: Vector,
    radius: float,
    view_direction: Vector,
    margin: float = 1.15,
    resolution: tuple[int, int] = (1920, 1920),
) -> None:
    """Add a camera along `view_direction` that frames all rendered meshes.

    Also sets the render resolution, since the framing depends on its aspect.

    Parameters
    ----------
    target
        Point the camera looks at, e.g. the center from `scene_bounds`.
    radius
        Radius of the scene, e.g. from `scene_bounds`.
    view_direction
        Direction from `target` to the camera.
    margin
        The meshes fill 1/margin of the frame along its tighter side.
    resolution
        Render resolution in pixels (x, y).

    """
    view_direction = view_direction.normalized()
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = resolution
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    # A long lens keeps the camera far back, so perspective doesn't distort the brain
    cam.data.lens = 120

    # Start outside the scene, looking along -view_direction, then let Blender
    # move the camera so the mesh vertices just fill the frame.
    cam.location = target + view_direction * 10 * radius
    cam.rotation_euler = (-view_direction).to_track_quat("-Z", "Y").to_euler()
    coords = [
        c
        for obj in scene.objects
        if _is_rendered_mesh(obj)
        for v in obj.data.vertices
        for c in obj.matrix_world @ v.co
    ]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    cam.location, _ = cam.camera_fit_coords(depsgraph, coords)
    # A shorter lens zooms out around the frame centre, leaving the margin.
    cam.data.lens /= margin


def add_light(view_direction: Vector, energy: float = 3.0) -> None:
    """Add a sun shining roughly from the camera, tilted towards superior.

    Parameters
    ----------
    view_direction
        Direction from the scene to the camera, as passed to `add_camera`.
    energy
        Sun strength.

    """
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", type="SUN"))
    sun.data.energy = energy
    bpy.context.scene.collection.objects.link(sun)
    key = -(view_direction.normalized() + SUPERIOR).normalized()
    sun.rotation_euler = key.to_track_quat("-Z", "Y").to_euler()


def setup_volume_render(preview: bool = False) -> None:
    """Set up the scene to render volumes with Cycles, on a dark background.

    Parameters
    ----------
    preview
        Whether to render fast at low quality (half resolution, few samples),
        to check framing, instead of at full quality.

    """
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    background = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = VOLUME_BACKGROUND
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"  # falls back to CPU when no GPU is set up
    scene.cycles.volume_step_rate = 1.0  # coarser steps under-sample dense tissue
    scene.render.resolution_percentage = 50 if preview else 100
    scene.cycles.samples = 16 if preview else 128
    scene.cycles.use_adaptive_sampling = not preview
    scene.cycles.use_denoising = True


def render(path: Path) -> None:
    """Render the active camera to a PNG, saving the scene next to it as .blend.

    The .blend lets the scene be reopened and tweaked in Blender.

    Parameters
    ----------
    path
        Where to write the PNG; missing parent folders are created.

    """
    path.parent.mkdir(parents=True, exist_ok=True)
    blend = path.with_suffix(".blend")
    blend.unlink(missing_ok=True)  # overwriting would leave a .blend1 backup
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True)
    scene = bpy.context.scene
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    print(f"Rendered {path}")
