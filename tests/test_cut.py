"""Tests for volume cut and camera geometry."""

import pytest

from brainblender.blender.cut import (
    SIDES,
    Axis,
    axis_extent,
    cut_position_mm,
    default_keep,
    kept_box,
    kept_interval,
    view_direction,
)

# Allen mouse template extents (AP, SI, LR) in mm
EXTENT_MM = (13.2, 8.0, 11.4)


def test_coronal_cut_keeping_posterior() -> None:
    """A-P cut a third in, keeping posterior, as in the template-cut scene."""
    pos = cut_position_mm(13.2, fraction=1 / 3)
    assert pos == pytest.approx(4.4)
    assert kept_interval(13.2, pos, "AP", default_keep("AP")) == pytest.approx(
        (4.4, 13.2)
    )
    assert view_direction("AP", "posterior") == pytest.approx((1.0, 1.5, 1.0))
    centre, _ = kept_box(EXTENT_MM, "AP", (4.4, 13.2))
    assert centre == pytest.approx((0.0, -2.2, 0.0))


def test_view_direction_other_axes_and_flip() -> None:
    """The camera sits on the removed side, above-right unless that's the cut."""
    assert view_direction("AP", "anterior") == pytest.approx((1.0, -1.5, 1.0))
    assert view_direction("SI", "inferior") == pytest.approx((1.0, 1.0, 1.5))
    assert view_direction("LR", "left") == pytest.approx((1.5, 1.0, 1.0))


@pytest.mark.parametrize(
    ("axis", "index"), [("LR", 0), ("AP", 1), ("SI", 2)], ids=["LR", "AP", "SI"]
)
def test_kept_box_lies_on_kept_side(axis: Axis, index: int) -> None:
    """The kept part is on the + side (right, anterior, superior) iff near is kept.

    The camera must be on the other side, facing the cut.
    """
    length = axis_extent(EXTENT_MM, axis)
    pos = cut_position_mm(length, fraction=0.25)
    for keep, sign in zip(SIDES[axis], (1, -1), strict=True):
        interval = kept_interval(length, pos, axis, keep)
        centre, radius = kept_box(EXTENT_MM, axis, interval)
        assert sign * centre[index] > 0
        assert [c for i, c in enumerate(centre) if i != index] == [0.0, 0.0]
        assert -sign * view_direction(axis, keep)[index] > 0
        assert radius < kept_box(EXTENT_MM, axis, (0.0, length))[1]


def test_mm_overrides_fraction() -> None:
    """A position in mm wins over a fraction."""
    assert cut_position_mm(13.2, fraction=0.5, mm=2.0) == 2.0


@pytest.mark.parametrize(
    "kwargs", [{"fraction": 0.0}, {"fraction": 1.2}, {"mm": 14.0}, {}]
)
def test_cut_position_out_of_range(kwargs: dict) -> None:
    """Positions outside the volume, or none at all, are rejected."""
    with pytest.raises(ValueError):
        cut_position_mm(13.2, **kwargs)


def test_kept_interval_rejects_side_of_other_axis() -> None:
    """Only the two sides of the cut axis can be kept."""
    with pytest.raises(ValueError, match="use anterior or posterior"):
        kept_interval(13.2, 4.4, "AP", "left")


def test_axis_extent_picks_from_zyx_extents() -> None:
    """Extents are stored (z, y, x) = (AP, SI, LR), as in volumes.json."""
    assert [axis_extent(EXTENT_MM, a) for a in ("AP", "SI", "LR")] == [
        13.2,
        8.0,
        11.4,
    ]
