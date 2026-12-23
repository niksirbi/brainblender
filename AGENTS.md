# AGENTS.md

## Project overview

**brainblender** is a Python tool for visualising BrainGlobe atlas meshes in Blender. It uses the [BrainGlobe Atlas API](https://brainglobe.info/) to fetch brain region meshes and is in early development.

## Tech stack

- Python 3.12+, managed with `uv`
- CLI via `typer`
- Brain atlas data via `brainglobe-atlasapi` v3 (OME-Zarr atlases on S3, cached in `~/.brainglobe/brainglobe-atlasapi/`)
- Mesh processing via `trimesh` (smoothing) + `pymeshlab` (decimation)
- Blender import via standalone `bpy` script

## Project structure

```
brainblender/
  __init__.py        # Package init
  cli.py             # CLI subcommands: info, list-regions, fetch-volumes, fetch-meshes, import-meshes, import-volumes
  atlas.py           # Atlas loading and region selection (explicit + hierarchy)
  mesh.py            # Smoothing, decimation, and normalization (trimesh)
  save.py            # PLY saving + meshes.json and volumes.json writing
  volume.py          # Volume display defaults (contrast window, opacity floor)
  blender/
    __init__.py
    import_meshes.py # Standalone Blender script (bpy + stdlib only)
    import_volumes.py # Standalone Blender script: loads volumes.json with Microscopy Nodes
    scene_setup.py   # Shared scene helpers: directions, camera, light, volume render settings, render
    cut.py           # Cut-plane and camera geometry for volume scenes (stdlib only)
    palette.py       # Named colours shared across scenes
scenes/<name>/       # One folder per scene workflow
  run.sh             # Fetch meshes or volumes (uv/CLI), then launch Blender with scene.py
  scene.py           # Runs inside Blender (bpy); reuses brainblender/blender helpers
                     # Scene data (<atlas>/, renders/) lives in $BRAINBLENDER_DATA_DIR/scenes/<name>/
                     # (default ~/brainblender-data; set per machine, see README)
pyproject.toml       # Project metadata, dependencies, and tool config
uv.lock              # Locked dependencies
.pre-commit-config.yaml  # Pre-commit hook configuration
```

## Development commands

```bash
uv run brainblender info <atlas>                     # Print atlas metadata
uv run brainblender list-regions <atlas> --depth 2   # Show region tree
uv run brainblender fetch-volumes <atlas> -v template,annotation --level 2  # Download levels s<max>..s2, write volumes.json
uv run brainblender fetch-meshes <atlas> --regions root  # Mesh pipeline, writes $BRAINBLENDER_DATA_DIR/<atlas>/ (meshes.json + meshes/)
uv run brainblender import-meshes <fetch_dir>  # Open Blender with the meshes (uses $BLENDER)
uv run brainblender import-volumes <fetch_dir>  # Open Blender with the volumes (needs Microscopy Nodes)
uv sync --group dev                   # Install dependencies including dev tools
uv run pre-commit install             # Set up pre-commit hooks (once after cloning)
uv run pre-commit run --all-files     # Run all hooks manually
uv run mypy brainblender/             # Type-check
uv run pytest                         # Run tests
uv run ruff check brainblender/       # Lint
uv run ruff format brainblender/      # Format
```

## Conventions

- Package layout: `brainblender/` (no `src/` layout)
- CLI entry point: `brainblender.cli:app` (registered in `[project.scripts]`)
- Type hints required
- Docstrings use NumPy style, kept consistent rather than strictly numpydoc-compliant:
  - Public functions get Parameters, Returns (or Yields) and Raises sections as they apply; private helpers, tests, scene scripts and typer commands (whose docstring is the `--help` text) only need a summary
  - Parameter headers are bare names: the type hints already give types and defaults. Returns and Yields keep their type line
  - Single backticks for Python names (parameters, functions, constants), double backticks for literal code (commands, values, paths, dict keys)
  - Leave a blank line before the closing quotes after the last section (ruff D413)
- Code quality enforced via pre-commit: ruff (lint + format), mypy, codespell
- Versioning via setuptools_scm (git tags); create `git tag v<X.Y.Z>` to cut a release
