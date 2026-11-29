# Volumes plan

Re-implements the volume features of PR #5 (branch `volume-scenes`) on top of
current `main`, with a volume API that mirrors the mesh API.
Delete this file once the work is merged.

## Mesh pattern to mirror

- `fetch-meshes ATLAS …` fetches several regions into a fetch folder
  (default `$BRAINBLENDER_DATA_DIR/ATLAS`, override with `-o`):
  `meshes.json` + PLY files under `meshes/`.
- `import-meshes FETCH_DIR` opens Blender with the meshes imported
  (via `$BLENDER`, running `brainblender/blender/import_meshes.py`).
- The manifest is the contract between the two; scenes call the same
  Blender-side `import_meshes()`.

## Volume API

| Meshes | Volumes |
|---|---|
| `fetch-meshes ATLAS [-o FETCH_DIR]` | `fetch-volumes ATLAS --level N [-o FETCH_DIR]` |
| `--regions HVC,RA` picks the meshes | `--volumes template,annotation` picks the volumes (default: `template`) |
| `FETCH_DIR/meshes.json`, one entry per region | `FETCH_DIR/volumes.json`, one entry per volume |
| `import-meshes FETCH_DIR` | `import-volumes FETCH_DIR` |
| `brainblender/blender/import_meshes.py` | `brainblender/blender/import_volumes.py` |

Decisions:

- One command for all volume kinds. `fetch-volumes` replaces `fetch-template`
  and `fetch-annotation` (as `fetch-meshes` replaced `export`); both already
  share `_fetch_pyramid`, and only the storage location differs.
- `--volumes` takes comma-separated names (or repeated flags, like `--regions`):
  `template`, `annotation`, or the name of an additional reference image.
  This replaces PR #5's `fetch-template --reference`.
  `info` lists the available names next to the pyramid levels.
- `--level` (replaces `--finest`) applies to every listed volume. Fetching still
  downloads every level from the coarsest down to `--level`; the manifest
  records `--level` as the one to import. If a volume lacks that level,
  fetching stops with a clear error.
- Both fetch commands write to the same fetch folder, default
  `$BRAINBLENDER_DATA_DIR/ATLAS` (`~/brainblender-data` if unset), so meshes
  and volumes of one atlas can be combined. Scenes use
  `$BRAINBLENDER_DATA_DIR/scenes/<scene>/<atlas>/`, with renders in
  `$BRAINBLENDER_DATA_DIR/scenes/<scene>/renders/`.
  The fetch folder is a staging area for the next import, not a cache:
  each fetch replaces its manifest. (Persistent caching stays with BrainGlobe.)
- The manifest points at the cached OME-Zarrs (it doesn't copy them).
  Top level: atlas name. Per volume: name, kind (template / annotation /
  reference), zarr path, level, voxel size, extent in mm, and for intensity
  images (template, references) the default contrast window and opacity floor.
  This replaces PR #5's `prepare-volume` command and `volume.json`.
- `import-volumes` loads intensity volumes with Microscopy Nodes and places
  them in mesh space (mm, centred, X right, Y anterior, Z superior), so meshes
  and volumes can be combined in one scene.
- Annotation *import* (Microscopy Nodes label volumes) is out of scope for now:
  `import-volumes` skips annotation entries with a message. Annotations can
  still be fetched, and the manifest format already covers them.

## Commits

1. **Fetch side.** `fetch-volumes` with `--volumes`, `--level` and `--output`,
   writing the manifest; remove `fetch-template`/`fetch-annotation`; `info`
   lists volume names. Port from `volume-scenes`: `brainblender/volume.py`
   (`default_window`, unequal y/x spacing check, empty-volume error),
   reference lookup from `brainblender/atlas.py` (`template_location`),
   `tests/synthetic.py`, `tests/test_volume.py`, and the reference tests in
   `tests/test_atlas.py`. Add `zarr` as a direct dependency.
   Update README "Working with volumes", AGENTS.md, and the
   `fetch-template` mentions elsewhere.
2. **Import side.** `import-volumes` CLI command plus
   `brainblender/blender/import_volumes.py`, built from
   `brainblender/blender/volume_setup.py` (load, pose like meshes, look).
   Port `tests/test_volume_scene.py` (headless Blender; skips without
   Microscopy Nodes).
3. **Template-cut scene.** Port `brainblender/blender/cut.py` + `tests/test_cut.py`
   and `scenes/allen-mouse-template-cut/`, rebuilt on `import_volumes()`.
4. **Smaller, independent items** (any order):
   - Save a `.blend` next to every scene render (no `.blend1` backup).
   - Pre-commit mypy hook runs `uv run mypy brainblender/`, and mypy skips
     Blender-only imports.

Dropped: PR #5's design doc under `docs/superpowers/specs/`.

## Known limitations carried over from PR #5

- Single cut plane only.
- Cut settings are validated only after the Microscopy Nodes load.
- Microscopy Nodes' slice-cube mode isn't forced to "shader".
- Computing the default window reads the whole level into memory
  (a lot for 10 µm `s0`).
