"""CLI commands for brainblender."""

import os
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import trimesh
import typer

from brainblender.atlas import (
    fetch_volume,
    get_region_metadata,
    load_atlas,
    pyramid_levels,
    resolve_regions,
    volume_entry,
)
from brainblender.mesh import decimate_many, to_trimesh
from brainblender.mesh import normalize as normalize_mesh
from brainblender.mesh import smooth as smooth_mesh
from brainblender.save import save_meshes, write_volumes_manifest
from brainblender.volume import volume_window

app = typer.Typer()


def data_dir() -> Path:
    """Return the folder brainblender saves its own files to.

    BrainGlobe's atlas cache is separate.

    Returns
    -------
    Path
        The BRAINBLENDER_DATA_DIR environment variable, or
        ``~/brainblender-data`` if it is unset or empty.

    """
    return Path(
        os.environ.get("BRAINBLENDER_DATA_DIR") or "~/brainblender-data"
    ).expanduser()


@app.command()
def info(
    atlas_name: Annotated[str, typer.Argument(help="BrainGlobe atlas name")],
) -> None:
    """Print atlas metadata and summary."""
    atlas = load_atlas(atlas_name)
    print(f"Atlas:      {atlas.atlas_name}")
    print(f"Species:    {atlas.metadata['species']}")
    print(f"Resolution: {atlas.resolution} um")
    print(f"Shape:      {atlas.shape} voxels")
    print(f"Regions:    {len(atlas.structures_list)}")
    print("Volumes and their levels:")
    volumes = pyramid_levels(atlas)
    width = max(len(name) for name in volumes) + 2
    for name, levels in volumes.items():
        print(f"  {name + ':':<{width}}" + ", ".join(f"{p} {s}" for p, s in levels))


@app.command()
def list_regions(
    atlas_name: Annotated[str, typer.Argument(help="BrainGlobe atlas name")],
    depth: Annotated[
        int, typer.Option(help="Levels to show below the starting region")
    ] = 1,
    children_of: Annotated[
        str,
        typer.Option(help="Region to start the tree from"),
    ] = "root",
) -> None:
    """Print region hierarchy as an indented tree."""
    atlas = load_atlas(atlas_name)

    def _print_tree(region_id: int, current_depth: int) -> None:
        structure = atlas.structures[region_id]
        acronym = structure["acronym"]
        name = structure["name"]
        indent = "  " * current_depth
        print(f"{indent}{acronym} ({name})")

        if current_depth >= depth:
            return

        children = atlas.hierarchy.children(region_id)
        for child in children:
            _print_tree(child.identifier, current_depth + 1)

    _print_tree(atlas.structures[children_of]["id"], 0)


@app.command("fetch-volumes")
def fetch_volumes(
    atlas_name: Annotated[str, typer.Argument(help="BrainGlobe atlas name")],
    volumes: Annotated[
        list[str] | None,
        typer.Option(
            "--volumes",
            "-v",
            help="Volumes to fetch (comma-separated or repeated; see `info`)",
        ),
    ] = None,
    level: Annotated[
        int,
        typer.Option(
            "--level", "-l", help="Finest pyramid level to fetch (0=full resolution)"
        ),
    ] = 0,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Folder to write to [default: $BRAINBLENDER_DATA_DIR/ATLAS]",
        ),
    ] = None,
) -> None:
    """Download atlas volumes, from the coarsest level down to --level.

    Writes volumes.json, pointing at the volumes in BrainGlobe's cache, with a
    default contrast window and opacity floor for templates and references.
    """
    atlas = load_atlas(atlas_name)
    output = output or data_dir() / atlas_name
    names = [n for value in volumes or ["template"] for n in value.split(",") if n]
    available = pyramid_levels(atlas)
    # Check every volume and build its manifest entry first,
    # so a bad name, level or unit fails before any download
    entries = []
    for name in names:
        if name not in available:
            raise typer.BadParameter(
                f"no volume {name!r}; available: {', '.join(available)}",
                param_hint="--volumes",
            )
        if not 0 <= level < len(available[name]):
            raise typer.BadParameter(
                f"{name} has no level {level}; it has 0..{len(available[name]) - 1}",
                param_hint="--level",
            )
        try:
            entries.append(volume_entry(atlas, name, level))
        except ValueError as e:
            raise typer.BadParameter(str(e), param_hint="--volumes") from e
    for name, entry in zip(names, entries, strict=True):
        typer.echo(f"{name}:")
        zarr_path = fetch_volume(atlas, name, level)
        typer.echo(f"  at {zarr_path}")
        if entry["kind"] != "annotation":
            fetched = [path for path, _ in available[name][level:]]  # finest first
            try:
                entry.update(volume_window(zarr_path, fetched))
            except ValueError as e:
                typer.echo(f"{name}: {e}", err=True)
                raise typer.Exit(code=1) from e
    write_volumes_manifest(output, atlas_name, atlas.metadata["species"], entries)
    typer.echo(f"Saved to {output}/")


@app.command("fetch-meshes")
def fetch_meshes(
    atlas_name: Annotated[str, typer.Argument(help="BrainGlobe atlas name")],
    regions: Annotated[
        list[str] | None,
        typer.Option(
            "--regions",
            "-r",
            help="Region acronyms to fetch (comma-separated or repeated)",
        ),
    ] = None,
    children_of: Annotated[
        str | None,
        typer.Option(help="Fetch children of this region (default: root)"),
    ] = None,
    hierarchy_depth: Annotated[
        int | None,
        typer.Option(
            "--depth",
            help="Levels below --children-of (default 1; shallower leaves included)",
        ),
    ] = None,
    max_faces: Annotated[
        int,
        typer.Option(
            "--max-faces",
            "-f",
            help="Decimate meshes with more faces than this (0=never)",
        ),
    ] = 100_000,
    smooth_iterations: Annotated[
        int,
        typer.Option(
            "--smooth", "-s", help="Smoothing iterations, after decimation (0=none)"
        ),
    ] = 5,
    smooth_method: Annotated[
        str, typer.Option(help="Smoothing method: taubin, laplacian, humphrey")
    ] = "taubin",
    jobs: Annotated[
        int,
        typer.Option(
            "--jobs",
            "-j",
            help="Meshes to decimate in parallel (0=one per CPU core)",
        ),
    ] = 0,
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            help="Folder to write to [default: $BRAINBLENDER_DATA_DIR/ATLAS]",
        ),
    ] = None,
) -> None:
    """Fetch region meshes, decimate and smooth them, and save them as PLY files."""
    atlas = load_atlas(atlas_name)
    output = output or data_dir() / atlas_name

    if regions:
        regions = [r for value in regions for r in value.split(",") if r]
    acronyms = resolve_regions(
        atlas, regions=regions, children_of=children_of, depth=hierarchy_depth
    )
    typer.echo(f"Processing {len(acronyms)} region(s) from '{atlas_name}'...")

    def raw_meshes() -> Iterator[trimesh.Trimesh]:
        for acronym in acronyms:
            raw_mesh = atlas.mesh_from_structure(acronym)
            mesh = to_trimesh(raw_mesh.points, raw_mesh.cells[0].data)
            yield normalize_mesh(mesh, atlas.resolution, atlas.shape)

    # Decimate first so smoothing acts at a similar scale on every mesh
    # A single region gains nothing from a worker process
    workers = min(jobs or os.cpu_count() or 1, len(acronyms))
    processed = (
        decimate_many(raw_meshes(), max_faces, jobs=workers)
        if max_faces > 0
        else raw_meshes()
    )
    meshes: list[tuple[dict, trimesh.Trimesh]] = []
    for acronym, mesh in zip(acronyms, processed, strict=True):
        if smooth_iterations > 0:
            mesh = smooth_mesh(mesh, iterations=smooth_iterations, method=smooth_method)  # type: ignore[arg-type]
        meshes.append((get_region_metadata(atlas, acronym), mesh))
        typer.echo(f"  {acronym}: {len(mesh.vertices)} verts, {len(mesh.faces)} faces")

    processing = {
        "max_faces": max_faces or None,
        "smoothing_iterations": smooth_iterations,
        "smoothing_method": smooth_method if smooth_iterations > 0 else None,
    }
    save_meshes(
        output_dir=output,
        atlas_name=atlas_name,
        species=atlas.metadata["species"],
        meshes=meshes,
        processing=processing,
    )
    typer.echo(f"Saved to {output}/")


BLENDER_SCRIPTS = Path(__file__).parent / "blender"
IMPORT_MESHES_SCRIPT = BLENDER_SCRIPTS / "import_meshes.py"
IMPORT_VOLUMES_SCRIPT = BLENDER_SCRIPTS / "import_volumes.py"


def _open_blender(script: Path, fetch_dir: Path, manifest: str, fetcher: str) -> None:
    """Run `script` in Blender on `fetch_dir`, which must hold `manifest`.

    Runs the Blender executable named by the BLENDER environment variable,
    or ``blender`` if it is unset, and exits with Blender's return code.
    """
    if not (fetch_dir / manifest).exists():
        raise typer.BadParameter(
            f"no {manifest} in {fetch_dir}; run {fetcher} first",
            param_hint="FETCH_DIR",
        )
    blender = os.environ.get("BLENDER") or "blender"
    if shutil.which(blender) is None:
        typer.echo(
            f"Blender not found ({blender!r}): put 'blender' on your PATH "
            "or set BLENDER (see README)",
            err=True,
        )
        raise typer.Exit(code=1)
    args = [blender, "--python", str(script), "--", str(fetch_dir.resolve())]
    raise typer.Exit(code=subprocess.run(args).returncode)


@app.command("import-meshes")
def import_meshes(
    fetch_dir: Annotated[Path, typer.Argument(help="Folder written by fetch-meshes")],
) -> None:
    """Open Blender with the fetched meshes imported."""
    _open_blender(IMPORT_MESHES_SCRIPT, fetch_dir, "meshes.json", "fetch-meshes")


@app.command("import-volumes")
def import_volumes(
    fetch_dir: Annotated[Path, typer.Argument(help="Folder written by fetch-volumes")],
) -> None:
    """Open Blender with the fetched volumes imported."""
    _open_blender(IMPORT_VOLUMES_SCRIPT, fetch_dir, "volumes.json", "fetch-volumes")
