"""Atlas loading and region selection."""

import json
from pathlib import Path

from brainglobe_atlasapi import BrainGlobeAtlas
from brainglobe_atlasapi.descriptors import (
    V3_ANNOTATION_NAME,
    V3_TEMPLATE_NAME,
    remote_url_s3,
)


def load_atlas(atlas_name: str) -> BrainGlobeAtlas:
    """Load a BrainGlobe atlas by name.

    Parameters
    ----------
    atlas_name
        Name of the atlas (e.g. ``"eurasian_blackcap_25um"``).

    Returns
    -------
    BrainGlobeAtlas
        The loaded atlas instance.

    """
    return BrainGlobeAtlas(atlas_name, check_latest=False)


def _get_regions_at_depth(atlas: BrainGlobeAtlas, parent: str, depth: int) -> list[str]:
    """Get region acronyms `depth` levels below `parent`.

    Branches that end sooner contribute their leaf instead, so the result is
    the leaves of the tree ``list-regions --depth`` prints, covering the whole parent.
    """
    parent_id = atlas.structures[parent]["id"]
    current_level = [parent_id]
    for _ in range(depth):
        next_level: list[int] = []
        for region_id in current_level:
            children = atlas.hierarchy.children(region_id)
            if children:
                next_level.extend(child.identifier for child in children)
            else:
                next_level.append(region_id)  # leaf above `depth`
        current_level = next_level
    return [atlas.structures[rid]["acronym"] for rid in current_level]


def resolve_regions(
    atlas: BrainGlobeAtlas,
    regions: list[str] | None = None,
    children_of: str | None = None,
    depth: int | None = None,
) -> list[str]:
    """Resolve a combined region specification to a flat list of acronyms.

    Parameters
    ----------
    atlas
        A loaded BrainGlobeAtlas instance.
    regions
        Explicit list of region acronyms.
    children_of
        Parent region acronym for hierarchy-based selection. Defaults to the
        root region, unless only `regions` are given.
    depth
        Hierarchy level below `children_of`; leaves above that level are
        included too. Defaults to 1 (the direct children) when `children_of`
        is given.

    Returns
    -------
    list[str]
        Deduplicated list of region acronyms.

    """
    result: set[str] = set()

    if regions:
        for r in regions:
            atlas.structures[r]  # validate existence
            result.add(r)

    if children_of is None and (depth is not None or not regions):
        children_of = atlas.structures[atlas.hierarchy.root]["acronym"]

    if children_of:
        depth = 1 if depth is None else depth
        result.update(_get_regions_at_depth(atlas, children_of, depth))

    return sorted(result)


def get_region_metadata(atlas: BrainGlobeAtlas, acronym: str) -> dict:
    """Return metadata dict for a region.

    Parameters
    ----------
    atlas
        A loaded BrainGlobeAtlas instance.
    acronym
        Region acronym.

    Returns
    -------
    dict
        Keys: acronym, name, id, color_rgb, parent.

    """
    structure = atlas.structures[acronym]
    id_path = structure["structure_id_path"]
    parent_acronym = None
    if len(id_path) > 1:
        parent_id = id_path[-2]
        parent_acronym = atlas.structures[parent_id]["acronym"]

    return {
        "acronym": structure["acronym"],
        "name": structure["name"],
        "id": structure["id"],
        "color_rgb": structure["rgb_triplet"],
        "parent": parent_acronym,
    }


def levels_to_fetch(n_levels: int, finest: int) -> list[int]:
    """Return pyramid levels from the coarsest down to `finest`.

    Parameters
    ----------
    n_levels
        Number of levels in the pyramid.
    finest
        Finest level to include (0 = full resolution).

    Returns
    -------
    list[int]
        Level indices, from ``n_levels - 1`` down to `finest`.

    Raises
    ------
    ValueError
        If `finest` is not a level of the pyramid.

    """
    if not 0 <= finest < n_levels:
        raise ValueError(f"Level must be in 0..{n_levels - 1}, got {finest}")
    return list(range(n_levels - 1, finest - 1, -1))


_UM_PER_UNIT = {"millimeter": 1000.0, "micrometer": 1.0}


def level_resolutions(multiscale: dict) -> list[tuple[str, str]]:
    """Label each pyramid level of an OME-Zarr multiscale with its voxel size.

    Parameters
    ----------
    multiscale
        One entry of the OME-Zarr ``multiscales`` list.

    Returns
    -------
    list[tuple[str, str]]
        ``(level path, voxel size)`` pairs from finest to coarsest,
        e.g. ``("s2", "50 um")``, or ``"0.519x1x0.519 um"`` for anisotropic voxels.

    """
    # Spatial axes carry a unit; a channel axis, if any, does not
    spatial = [i for i, ax in enumerate(multiscale["axes"]) if ax.get("unit")]
    unit = multiscale["axes"][spatial[0]]["unit"]
    factor, label = (_UM_PER_UNIT[unit], "um") if unit in _UM_PER_UNIT else (1, unit)
    levels = []
    for dataset in multiscale["datasets"]:
        scale = dataset["coordinateTransformations"][0]["scale"]
        sizes = [f"{round(scale[i] * factor, 6):g}" for i in spatial]
        size = sizes[0] if len(set(sizes)) == 1 else "x".join(sizes)
        levels.append((dataset["path"], f"{size} {label}"))
    return levels


def _read_multiscale(zarr_path: Path) -> dict:
    """Read the first multiscale entry of a local OME-Zarr's metadata."""
    attrs = json.loads((zarr_path / "zarr.json").read_text())["attributes"]
    return attrs["ome"]["multiscales"][0]


def volume_locations(metadata: dict) -> dict[str, tuple[str, str]]:
    """Return the storage location and file name of every volume in an atlas.

    Parameters
    ----------
    metadata
        Atlas metadata (``BrainGlobeAtlas.metadata``).

    Returns
    -------
    dict[str, tuple[str, str]]
        ``{name: (location, file name)}`` for ``"template"``, ``"annotation"``
        and each additional reference (by its name), with locations relative
        to the BrainGlobe directory.

    """
    annotation_set = metadata["annotation_set"]
    locations = {
        "template": (annotation_set["template"]["location"][1:], V3_TEMPLATE_NAME),
        "annotation": (annotation_set["location"][1:], V3_ANNOTATION_NAME),
    }
    for ref in metadata.get("additional_references", []):
        locations[ref["name"]] = (ref["location"][1:], V3_TEMPLATE_NAME)
    return locations


def pyramid_levels(atlas: BrainGlobeAtlas) -> dict[str, list[tuple[str, str]]]:
    """Return the pyramid levels of every volume with their voxel sizes.

    Parameters
    ----------
    atlas
        A loaded BrainGlobeAtlas instance.

    Returns
    -------
    dict[str, list[tuple[str, str]]]
        ``{volume name: levels}``, keyed as in `volume_locations`, each as
        returned by `level_resolutions`.

    """
    return {
        name: level_resolutions(_read_multiscale(atlas.root_dir / loc / file))
        for name, (loc, file) in volume_locations(atlas.metadata).items()
    }


def fetch_volume(atlas: BrainGlobeAtlas, name: str, level: int) -> Path:
    """Download a volume's pyramid levels from the coarsest down to `level`.

    Levels already on disk are skipped.

    Parameters
    ----------
    atlas
        A loaded BrainGlobeAtlas instance.
    name
        Volume name, as returned by `volume_locations` (e.g. ``"template"``,
        ``"annotation"``, or an additional reference).
    level
        Finest pyramid level to download (0 = full resolution).

    Returns
    -------
    Path
        Local path of the volume's OME-Zarr.

    """
    location, file = volume_locations(atlas.metadata)[name]
    zarr_path = atlas.root_dir / location / file
    levels = level_resolutions(_read_multiscale(zarr_path))
    for i in levels_to_fetch(len(levels), level):
        path, size = levels[i]
        if (zarr_path / path / "c").exists():  # same check the atlas API uses
            print(f"  {path} ({size}): already downloaded")
            continue
        print(f"  {path} ({size}): downloading...")
        remote = remote_url_s3.format(f"{location}/{file}/{path}/")
        atlas.fs.get(remote, str(zarr_path / path), recursive=True)
    return zarr_path


def volume_entry(atlas: BrainGlobeAtlas, name: str, level: int) -> dict:
    """Describe one level of a volume, for the volumes manifest.

    Reads only OME-Zarr metadata, which BrainGlobe downloads with the atlas.

    Parameters
    ----------
    atlas
        A loaded BrainGlobeAtlas instance.
    name
        Volume name, as in `volume_locations`.
    level
        Pyramid level to describe (0 = full resolution).

    Returns
    -------
    dict
        Keys: name, kind (template, annotation or reference), zarr (absolute
        path), level (the level's path in the zarr, e.g. ``"s2"``), axes, and
        voxel_size_mm, shape, extent_mm and origin_mm, all in the order of
        axes. origin_mm is the level's OME-Zarr translation: the position
        of its first voxel (0 if the level has none).

    Raises
    ------
    ValueError
        If the volume's spatial unit is neither millimeter nor micrometer.

    """
    location, file = volume_locations(atlas.metadata)[name]
    zarr_path = atlas.root_dir / location / file
    multiscale = _read_multiscale(zarr_path)
    axes = multiscale["axes"]
    spatial = [i for i, ax in enumerate(axes) if ax.get("unit")]
    unit = axes[spatial[0]]["unit"]
    if unit not in _UM_PER_UNIT:
        raise ValueError(f"{name}: unsupported unit {unit!r}")
    mm = _UM_PER_UNIT[unit] / 1000
    dataset = multiscale["datasets"][level]
    transforms = {t["type"]: t for t in dataset["coordinateTransformations"]}
    scale = transforms["scale"]["scale"]
    translation = transforms.get("translation", {}).get("translation", [0] * len(axes))
    level_meta = json.loads((zarr_path / dataset["path"] / "zarr.json").read_text())
    voxel = [round(scale[i] * mm, 9) for i in spatial]
    shape = [level_meta["shape"][i] for i in spatial]
    return {
        "name": name,
        "kind": name if name in ("template", "annotation") else "reference",
        "zarr": str(zarr_path),
        "level": dataset["path"],
        "axes": [axes[i]["name"] for i in spatial],
        "voxel_size_mm": voxel,
        "shape": shape,
        "extent_mm": [round(n * v, 9) for n, v in zip(shape, voxel, strict=True)],
        "origin_mm": [round(translation[i] * mm, 9) for i in spatial],
    }
