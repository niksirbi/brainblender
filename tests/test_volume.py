"""Tests for volume display defaults."""

from pathlib import Path

import numpy as np
import pytest
import zarr

from brainblender import volume
from brainblender.volume import (
    TISSUE_MIN,
    WINDOW_PERCENTILES,
    default_window,
    volume_window,
)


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


def test_volume_window_normalizes_by_level_max(tmp_path: Path) -> None:
    """The window comes from the level's voxels, normalized by its max + 1."""
    data = np.zeros((10, 10, 10), np.uint16)
    data[2:8, 2:8, 2:8] = np.arange(100, 316).reshape(6, 6, 6)
    zarr.create_array(tmp_path / "s0", data=data, zarr_format=3)

    defaults = volume_window(tmp_path, ["s0"])

    lo, hi, floor = default_window(data / (data.max() + 1))
    assert defaults["window"] == pytest.approx([lo, hi], abs=1e-6)
    assert defaults["floor"] == pytest.approx(floor, abs=1e-6)
    assert defaults["window_level"] == "s0"


@pytest.mark.parametrize(
    ("max_voxels", "expected"),
    [(1000, "s0"), (100, "s1"), (64, "s1"), (4, "s2")],
)
def test_volume_window_uses_finest_level_under_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, max_voxels: int, expected: str
) -> None:
    """The finest level within MAX_WINDOW_VOXELS is used, else the coarsest."""
    for i, n in enumerate((8, 4, 2)):  # 512, 64 and 8 voxels
        data = np.arange(1, n**3 + 1, dtype=np.uint16).reshape(n, n, n)
        zarr.create_array(tmp_path / f"s{i}", data=data, zarr_format=3)
    monkeypatch.setattr(volume, "MAX_WINDOW_VOXELS", max_voxels)

    defaults = volume_window(tmp_path, ["s0", "s1", "s2"])

    assert defaults["window_level"] == expected


def test_volume_window_rejects_level_without_data(tmp_path: Path) -> None:
    """A level whose chunks were never downloaded reads as zeros: an error."""
    zarr.create_array(tmp_path / "s0", shape=(4, 4, 4), dtype=np.uint16)
    with pytest.raises(ValueError, match="empty"):
        volume_window(tmp_path, ["s0"])
