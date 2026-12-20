"""Tests for volume display defaults."""

import numpy as np
import pytest

from brainblender.volume import TISSUE_MIN, WINDOW_PERCENTILES, default_window


def test_default_window_percentiles() -> None:
    """Window is taken from percentiles of the tissue voxels only."""
    background = np.zeros(1000)
    tissue = np.linspace(0.03, 0.5, 1000)
    lo, hi, _ = default_window(np.concatenate([background, tissue]))
    assert [lo, hi] == pytest.approx(np.percentile(tissue, WINDOW_PERCENTILES))


def test_default_floor_keeps_window_tissue_visible() -> None:
    """The floor sits between TISSUE_MIN and lo, hiding no tissue in the window."""
    background = np.zeros(500)
    tissue = np.concatenate([np.full(200, 0.2), np.full(800, 1.0)])
    lo, _, floor = default_window(np.concatenate([background, tissue]))
    assert TISSUE_MIN < floor < lo


def test_default_window_rejects_empty_volume() -> None:
    """An all-background volume (e.g. not downloaded) is an error."""
    with pytest.raises(ValueError, match="empty"):
        default_window(np.zeros(100))
