"""Save processed meshes to PLY files, and write the meshes and volumes manifests."""

import json
from pathlib import Path

import trimesh


def write_manifest(
    output_dir: Path,
    atlas_name: str,
    species: str,
    regions: list[dict],
    processing: dict,
) -> None:
    """Write meshes.json summarizing the saved meshes.

    Parameters
    ----------
    output_dir:
        Fetch folder to write meshes.json to.
    atlas_name:
        Name of the source atlas.
    species:
        Species name from atlas metadata.
    regions:
        List of region metadata dicts (must include 'file', relative to
        `output_dir`, 'n_vertices' and 'n_faces' in addition to atlas
        metadata fields).
    processing:
        Dict describing processing parameters applied.

    """
    manifest = {
        "atlas": atlas_name,
        "species": species,
        "processing": processing,
        "regions": regions,
    }
    manifest_path = output_dir / "meshes.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))


def save_meshes(
    output_dir: Path,
    atlas_name: str,
    species: str,
    meshes: list[tuple[dict, trimesh.Trimesh]],
    processing: dict,
) -> None:
    """Save all meshes to PLY and write the manifest.

    The PLY files go in ``output_dir/meshes/``, next to ``output_dir/meshes.json``.

    Parameters
    ----------
    output_dir:
        Fetch folder (created if it doesn't exist).
    atlas_name:
        Name of the source atlas.
    species:
        Species name from atlas metadata.
    meshes:
        List of (region_metadata, processed_mesh) tuples.
    processing:
        Dict describing processing parameters applied.

    """
    (output_dir / "meshes").mkdir(parents=True, exist_ok=True)

    regions_manifest: list[dict] = []
    for metadata, mesh in meshes:
        # Some acronyms contain "/" (e.g. layer 2/3), which isn't valid in a filename
        filename = f"meshes/{metadata['acronym'].replace('/', '_')}.ply"
        mesh.export(str(output_dir / filename))
        regions_manifest.append(
            {
                **metadata,
                "file": filename,
                "n_vertices": len(mesh.vertices),
                "n_faces": len(mesh.faces),
            }
        )

    write_manifest(output_dir, atlas_name, species, regions_manifest, processing)


def write_volumes_manifest(
    output_dir: Path, atlas_name: str, species: str, volumes: list[dict]
) -> None:
    """Write volumes.json, listing the volumes to import.

    The volumes themselves stay in BrainGlobe's cache; the manifest points at them.

    Parameters
    ----------
    output_dir:
        Fetch folder (created if it doesn't exist).
    atlas_name:
        Name of the source atlas.
    species:
        Species name from atlas metadata.
    volumes:
        One dict per volume, as returned by `brainblender.atlas.volume_entry`.

    """
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"atlas": atlas_name, "species": species, "volumes": volumes}
    (output_dir / "volumes.json").write_text(json.dumps(manifest, indent=2))
