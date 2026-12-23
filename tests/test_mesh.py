"""Tests for mesh processing."""

import numpy as np
import pytest
import trimesh

from brainblender.mesh import decimate, decimate_many, normalize


def test_decimate_caps_faces_and_stays_watertight():
    """Decimation reaches the face cap without breaking the surface."""
    sphere = trimesh.creation.icosphere(subdivisions=5)

    decimated = decimate(sphere, max_faces=1000)

    assert len(decimated.faces) <= 1000
    assert decimated.is_watertight
    assert decimated.volume > 0  # normals still point outward


def test_decimate_leaves_light_meshes_untouched():
    """Meshes at or below the cap are returned as they are."""
    sphere = trimesh.creation.icosphere(subdivisions=2)

    assert decimate(sphere, max_faces=len(sphere.faces)) is sphere


def test_decimate_many_matches_serial_and_keeps_order():
    """Parallel decimation yields the same meshes, in input order."""
    meshes = [trimesh.creation.icosphere(subdivisions=n) for n in (4, 1, 5)]

    serial = list(decimate_many(meshes, max_faces=500, jobs=1))
    parallel = list(decimate_many(meshes, max_faces=500, jobs=2))

    assert [len(m.faces) for m in parallel] == [500, 80, 500]
    for a, b in zip(serial, parallel, strict=True):
        assert (a.faces == b.faces).all()
        assert (a.vertices == b.vertices).all()


def test_normalize_maps_asr_to_mesh_space() -> None:
    """A box near the right, superior, anterior corner lands at +X, +Y, +Z.

    Atlas coordinates are ``asr`` in µm; mesh space is ``lpi`` in mm (X right,
    Y anterior, Z superior), centred on the atlas.
    """
    # Atlas of 40 x 30 x 20 voxels of 100 µm (AP, SI, LR): centre (2000, 1500, 1000)
    box = trimesh.creation.box(bounds=[[500, 400, 200], [1200, 900, 500]])

    mesh = normalize(box, (100, 100, 100), (40, 30, 20))

    # X = (1000 - LR) / 1000, Y = (2000 - AP) / 1000, Z = (1500 - SI) / 1000
    assert mesh.bounds == pytest.approx(np.array([[0.5, 0.8, 0.6], [0.8, 1.5, 1.1]]))
    assert mesh.volume > 0  # the reflection didn't turn the normals inward
