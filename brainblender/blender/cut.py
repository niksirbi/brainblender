"""Cut-plane and camera geometry for volume scenes (stdlib only, no bpy).

Positions are in mesh space: mm, centred on the volume, X right, Y anterior,
Z superior ("lpi" in brainglobe-space terms). Cut positions are measured from
the anterior, superior or right end of the volume.
"""

import math
from typing import Literal

Axis = Literal["AP", "SI", "LR"]
Vec = tuple[float, float, float]

# (near end, far end) per axis; positions are measured from the near end.
SIDES: dict[str, tuple[str, str]] = {
    "AP": ("anterior", "posterior"),
    "SI": ("superior", "inferior"),
    "LR": ("right", "left"),
}
# Mesh-space index of each axis, and its index in (z, y, x) extents.
_MESH_INDEX = {"LR": 0, "AP": 1, "SI": 2}
_EXTENT_INDEX = {"AP": 0, "SI": 1, "LR": 2}
# How much more the camera faces the cut than it looks along the other axes.
CUT_FACING_WEIGHT = 1.5


def axis_extent(extent_mm: Vec, axis: Axis) -> float:
    """Return a volume's extent along an anatomical axis.

    Parameters
    ----------
    extent_mm
        Extent in the zarr's axis order (z, y, x), i.e. (AP, SI, LR), as in
        volumes.json.
    axis
        Anatomical axis. One of ``"AP"``, ``"SI"``, ``"LR"``.

    Returns
    -------
    float
        The extent along `axis`, in mm.

    """
    return extent_mm[_EXTENT_INDEX[axis]]


def default_keep(axis: Axis) -> str:
    """Return the side kept by default: posterior, inferior or left.

    Parameters
    ----------
    axis
        Anatomical axis of the cut. One of ``"AP"``, ``"SI"``, ``"LR"``.

    Returns
    -------
    str
        The far side of `axis`.

    """
    return SIDES[axis][1]


def cut_position_mm(
    extent_mm: float, fraction: float | None = None, mm: float | None = None
) -> float:
    """Return the cut position in mm from the near end of its axis.

    Parameters
    ----------
    extent_mm
        Extent of the volume along the cut axis.
    fraction
        Cut position as a fraction of `extent_mm`.
    mm
        Cut position in mm; overrides `fraction`.

    Returns
    -------
    float
        The cut position, in mm from the near end.

    Raises
    ------
    ValueError
        If neither `fraction` nor `mm` is given, or the cut is outside the
        volume.

    """
    if mm is not None:
        position = mm
    elif fraction is not None:
        position = fraction * extent_mm
    else:
        raise ValueError("Give the cut position as a fraction or in mm")
    if not 0 < position < extent_mm:
        raise ValueError(
            f"Cut at {position:g} mm is outside the volume (0-{extent_mm:g} mm)"
        )
    return position


def kept_interval(
    extent_mm: float, position_mm: float, axis: Axis, keep: str
) -> tuple[float, float]:
    """Return the span kept along the cut axis.

    Parameters
    ----------
    extent_mm
        Extent of the volume along `axis`.
    position_mm
        Cut position, in mm from the near end.
    axis
        Anatomical axis of the cut. One of ``"AP"``, ``"SI"``, ``"LR"``.
    keep
        Side to keep, e.g. ``"posterior"`` when cutting ``"AP"``.

    Returns
    -------
    tuple[float, float]
        ``(start, end)`` of the kept span, in mm from the near end.

    Raises
    ------
    ValueError
        If `keep` is not a side of `axis`.

    """
    near, far = SIDES[axis]
    if keep == far:
        return position_mm, extent_mm
    if keep == near:
        return 0.0, position_mm
    raise ValueError(f"Can't keep '{keep}' when cutting {axis}; use {near} or {far}")


def view_direction(axis: Axis, keep: str) -> Vec:
    """Return a camera direction that faces the cut obliquely.

    The camera is on the removed side, so the kept part is behind the cut face,
    and otherwise looks from the right, anterior and superior.

    Parameters
    ----------
    axis
        Anatomical axis of the cut. One of ``"AP"``, ``"SI"``, ``"LR"``.
    keep
        Side kept.

    Returns
    -------
    tuple[float, float, float]
        Direction from the volume to the camera, in mesh space (not normalized).

    Raises
    ------
    ValueError
        If `keep` is not a side of `axis`.

    """
    if keep not in SIDES[axis]:
        raise ValueError(f"Can't keep '{keep}' when cutting {axis}")
    sign = 1.0 if keep == default_keep(axis) else -1.0
    direction = [1.0, 1.0, 1.0]  # right + anterior + superior
    direction[_MESH_INDEX[axis]] = sign * CUT_FACING_WEIGHT
    return (direction[0], direction[1], direction[2])


def kept_box(
    extent_mm: Vec, axis: Axis, interval: tuple[float, float]
) -> tuple[Vec, float]:
    """Return the centre and bounding radius of the part kept after a cut.

    Parameters
    ----------
    extent_mm
        Extent of the volume in the zarr's axis order (z, y, x), i.e.
        (AP, SI, LR), as in volumes.json.
    axis
        Anatomical axis of the cut. One of ``"AP"``, ``"SI"``, ``"LR"``.
    interval
        Kept span along `axis`, as returned by `kept_interval`.

    Returns
    -------
    tuple[tuple[float, float, float], float]
        ``(centre, radius)``: the kept box's centre in mesh space, and half
        its diagonal.

    """
    sizes = [axis_extent(extent_mm, a) for a in ("LR", "AP", "SI")]  # X, Y, Z
    centre = [0.0, 0.0, 0.0]
    i = _MESH_INDEX[axis]
    lo, hi = interval
    centre[i] = sizes[i] / 2 - (lo + hi) / 2  # near end is the + side
    sizes[i] = hi - lo
    radius = math.sqrt(sum(s * s for s in sizes)) / 2
    return (centre[0], centre[1], centre[2]), radius
