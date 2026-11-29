"""Tests for CLI commands that don't need a downloaded atlas."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from brainglobe_atlasapi.descriptors import V3_TEMPLATE_NAME
from typer.testing import CliRunner

from brainblender import cli
from brainblender.atlas import volume_locations
from brainblender.cli import IMPORT_SCRIPT, app

runner = CliRunner()


def test_import_meshes_launches_blender_with_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """import-meshes runs $BLENDER with the import script and the fetch folder."""
    fetch_dir = tmp_path / "atlas"
    fetch_dir.mkdir()
    (fetch_dir / "meshes.json").write_text("{}")
    args_file = tmp_path / "args.txt"
    fake_blender = tmp_path / "fake-blender"
    fake_blender.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {args_file}\n')
    fake_blender.chmod(0o755)
    monkeypatch.setenv("BLENDER", str(fake_blender))

    result = runner.invoke(app, ["import-meshes", str(fetch_dir)])

    assert result.exit_code == 0, result.output
    assert args_file.read_text().split() == [
        "--python",
        str(IMPORT_SCRIPT),
        "--",
        str(fetch_dir.resolve()),
    ]


def test_import_meshes_needs_a_manifest(tmp_path: Path) -> None:
    """A folder without meshes.json is rejected before Blender starts."""
    result = runner.invoke(app, ["import-meshes", str(tmp_path)])
    assert result.exit_code != 0
    assert "fetch-meshes" in result.output


def fake_atlas(root: Path, n_levels: int) -> SimpleNamespace:
    """Atlas with a template and annotation, each with only OME-Zarr metadata."""
    axes = [{"name": n, "type": "space", "unit": "micrometer"} for n in "zyx"]
    datasets = [
        {
            "path": f"s{i}",
            "coordinateTransformations": [{"type": "scale", "scale": [2**i] * 3}],
        }
        for i in range(n_levels)
    ]
    attrs = {"ome": {"multiscales": [{"axes": axes, "datasets": datasets}]}}
    metadata = {
        "annotation_set": {
            "location": "/annotation",
            "template": {"location": "/template"},
        }
    }
    atlas = SimpleNamespace(root_dir=root, metadata=metadata)
    for location, file in volume_locations(metadata).values():
        zarr_dir = root / location / file
        zarr_dir.mkdir(parents=True)
        (zarr_dir / "zarr.json").write_text(json.dumps({"attributes": attrs}))
    return atlas


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--volumes", "template,nope"], "no volume 'nope'"),
        (["--volumes", "annotation", "--level", "3"], "annotation has no level 3"),
    ],
)
def test_fetch_volumes_rejects_bad_options_before_downloading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str], message: str
) -> None:
    """Unknown volume names and missing levels fail before any download."""
    monkeypatch.setattr(cli, "load_atlas", lambda name: fake_atlas(tmp_path, 3))

    result = runner.invoke(app, ["fetch-volumes", "x", *args])

    assert result.exit_code != 0
    assert message in " ".join(result.output.split())
    assert not (tmp_path / "template" / V3_TEMPLATE_NAME / "s0").exists()
