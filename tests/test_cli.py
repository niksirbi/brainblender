"""Tests for CLI commands that don't need a downloaded atlas."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import zarr
from brainglobe_atlasapi.descriptors import V3_TEMPLATE_NAME
from typer.testing import CliRunner

from brainblender import cli
from brainblender.atlas import volume_locations
from brainblender.cli import IMPORT_MESHES_SCRIPT, IMPORT_VOLUMES_SCRIPT, app

runner = CliRunner()


IMPORT_COMMANDS = pytest.mark.parametrize(
    ("command", "manifest", "script", "fetcher"),
    [
        ("import-meshes", "meshes.json", IMPORT_MESHES_SCRIPT, "fetch-meshes"),
        ("import-volumes", "volumes.json", IMPORT_VOLUMES_SCRIPT, "fetch-volumes"),
    ],
)


@IMPORT_COMMANDS
def test_import_launches_blender_with_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    manifest: str,
    script: Path,
    fetcher: str,
) -> None:
    """Import commands run $BLENDER with their script and the fetch folder."""
    fetch_dir = tmp_path / "atlas"
    fetch_dir.mkdir()
    (fetch_dir / manifest).write_text("{}")
    args_file = tmp_path / "args.txt"
    fake_blender = tmp_path / "fake-blender"
    fake_blender.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {args_file}\n')
    fake_blender.chmod(0o755)
    monkeypatch.setenv("BLENDER", str(fake_blender))

    result = runner.invoke(app, [command, str(fetch_dir)])

    assert result.exit_code == 0, result.output
    assert script.exists()
    assert args_file.read_text().split() == [
        "--python",
        str(script),
        "--",
        str(fetch_dir.resolve()),
    ]


@IMPORT_COMMANDS
def test_import_needs_a_manifest(
    tmp_path: Path, command: str, manifest: str, script: Path, fetcher: str
) -> None:
    """A folder without the manifest is rejected before Blender starts."""
    result = runner.invoke(app, [command, str(tmp_path)])
    assert result.exit_code != 0
    assert fetcher in result.output


def fake_atlas(root: Path, n_levels: int, unit: str = "micrometer") -> SimpleNamespace:
    """Atlas with a template, annotation and reference, with only OME-Zarr metadata.

    Level ``s<i>`` has 25 * 2**i um voxels, shape (8, 6, 4) // 2**i, and
    a translation of half its voxel size minus half that of ``s0``.
    Downloads are recorded in ``atlas.downloads`` and fill the level with
    voxels counting up from 0 (0, 1, 2, ...).
    """
    axes = [{"name": n, "type": "space", "unit": unit} for n in "zyx"]
    datasets = [
        {
            "path": f"s{i}",
            "coordinateTransformations": [
                {"type": "scale", "scale": [25 * 2**i] * 3},
                {"type": "translation", "translation": [12.5 * (2**i - 1)] * 3},
            ],
        }
        for i in range(n_levels)
    ]
    attrs = {"ome": {"multiscales": [{"axes": axes, "datasets": datasets}]}}
    metadata = {
        "species": "Mus musculus",
        "annotation_set": {
            "location": "/annotation",
            "template": {"location": "/template"},
        },
        "additional_references": [{"name": "ref", "location": "/ref"}],
    }
    downloads: list[str] = []

    def download(remote: str, local: str, recursive: bool) -> None:
        downloads.append(local)
        level = zarr.open_array(local, mode="r+")
        level[:] = np.arange(level.size).reshape(level.shape)

    atlas = SimpleNamespace(
        root_dir=root,
        metadata=metadata,
        downloads=downloads,
        fs=SimpleNamespace(get=download),
    )
    for location, file in volume_locations(metadata).values():
        zarr_dir = root / location / file
        zarr_dir.mkdir(parents=True)
        (zarr_dir / "zarr.json").write_text(json.dumps({"attributes": attrs}))
        for i in range(n_levels):
            shape = [n // 2**i for n in (8, 6, 4)]
            zarr.create_array(zarr_dir / f"s{i}", shape=shape, dtype=np.uint16)
    return atlas


@pytest.mark.parametrize(
    ("args", "unit", "message"),
    [
        (["--volumes", "template,nope"], "micrometer", "no volume 'nope'"),
        (
            ["-v", "annotation", "--level", "3"],
            "micrometer",
            "annotation has no level 3",
        ),
        (
            ["-v", "template,annotation"],
            "parsec",
            "template: unsupported unit 'parsec'",
        ),
    ],
)
def test_fetch_volumes_rejects_bad_options_before_downloading(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    unit: str,
    message: str,
) -> None:
    """Unknown names, missing levels and unsupported units fail before downloading."""
    atlas = fake_atlas(tmp_path, 3, unit=unit)
    monkeypatch.setattr(cli, "load_atlas", lambda name: atlas)

    result = runner.invoke(app, ["fetch-volumes", "x", *args, "-o", str(tmp_path)])

    assert result.exit_code != 0
    assert message in " ".join(result.output.split())
    assert atlas.downloads == []
    assert not (tmp_path / "volumes.json").exists()


def test_fetch_volumes_writes_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """volumes.json describes the chosen level of each volume, in mm.

    Templates and references also get contrast defaults; annotations don't.
    """
    atlas = fake_atlas(tmp_path / "brainglobe", 3)
    monkeypatch.setattr(cli, "load_atlas", lambda name: atlas)
    out = tmp_path / "fetch"

    volumes = "template,annotation,ref"
    args = ["fetch-volumes", "x", "-v", volumes, "--level", "1", "-o", str(out)]
    result = runner.invoke(app, args)

    assert result.exit_code == 0, result.output
    assert len(atlas.downloads) == 3 * 2  # levels s2 and s1 of each volume
    manifest = json.loads((out / "volumes.json").read_text())
    assert manifest["atlas"] == "x"
    assert manifest["species"] == "Mus musculus"
    template, annotation, ref = manifest["volumes"]
    assert template == {
        "name": "template",
        "kind": "template",
        "zarr": str(tmp_path / "brainglobe" / "template" / V3_TEMPLATE_NAME),
        "level": "s1",
        "axes": ["z", "y", "x"],
        "voxel_size_mm": [0.05, 0.05, 0.05],
        "shape": [4, 3, 2],
        "extent_mm": [0.2, 0.15, 0.1],
        "origin_mm": [0.0125, 0.0125, 0.0125],
        # s1 holds 0..23, normalized by 24; tissue is 1..23, so the 2nd and 95th
        # percentiles are 1.44/24 and 21.9/24, and the floor (0.02 + 0.06) / 2
        "window": [0.06, 0.9125],
        "floor": 0.04,
        "window_level": "s1",
    }
    assert annotation["kind"] == "annotation"
    assert "window" not in annotation and "floor" not in annotation
    assert (ref["name"], ref["kind"]) == ("ref", "reference")
    assert ref["window"] == template["window"]
