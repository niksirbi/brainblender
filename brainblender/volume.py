"""Display defaults for intensity volumes."""

import numpy as np

# Normalized intensity (0..1) below which voxels count as background.
# Voxels above this threshold are considered "tissue".
TISSUE_MIN = 0.02
# Percentiles (0-100) of tissue intensities giving the default contrast window.
WINDOW_PERCENTILES = (2, 95)


def default_window(normalized: np.ndarray) -> tuple[float, float, float]:
    """Return a default contrast window and opacity floor for a volume.

    The contrast window sets the colour mapping of voxel intensities to the display
    range. For example, with a gray-scale colour map, voxels below the lower bound
    ``lo`` of the window are black, voxels above the upper bound ``hi`` are white,
    and voxels in between are shades of gray. ``lo`` and ``hi`` are set to the
    ``WINDOW_PERCENTILES`` of the tissue voxels, i.e. those above ``TISSUE_MIN``.

    Voxels below the opacity floor are fully transparent. By default, ``floor`` is set
    to be halfway between ``TISSUE_MIN`` and ``lo``. This way it hides the background
    and soft brain edge, but not the tissue inside the contrast window.

    Parameters
    ----------
    normalized : np.ndarray
        Voxel intensities normalized to 0..1 (value / (max + 1)).

    Returns
    -------
    tuple[float, float, float]
        ``(lo, hi, floor)``: the contrast window and the opacity floor.

    Raises
    ------
    ValueError
        If no voxel is above background, e.g. because the data was never downloaded.

    """
    tissue = normalized[normalized > TISSUE_MIN]
    if tissue.size == 0:
        raise ValueError(
            "The volume is empty (no voxels above background); was its data downloaded?"
        )
    lo, hi = np.percentile(tissue, WINDOW_PERCENTILES)
    floor = (TISSUE_MIN + float(lo)) / 2
    return float(lo), float(hi), floor
