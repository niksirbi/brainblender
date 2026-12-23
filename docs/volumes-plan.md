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
  Top level: atlas name and species. Per volume: name, kind (template /
  annotation / reference), zarr path, level, axes, voxel size, shape, extent
  and origin in mm, and for intensity images (template, references) the
  default contrast window, opacity floor and `window_level`.
  This replaces PR #5's `prepare-volume` command and `volume.json`.
- The contrast defaults need voxel data, so they are computed after the
  download, from the finest fetched level with at most `MAX_WINDOW_VOXELS`
  (256³) voxels, or the coarsest if none is that small. On the Allen mouse
  template, coarser levels give the same window to within ~1-3%; the level
  used is recorded as `window_level`.
- `import-volumes` loads intensity volumes with Microscopy Nodes and places
  them in mesh space (mm, centred, X right, Y anterior, Z superior), so meshes
  and volumes can be combined in one scene. Placement centres each volume by
  its extent; `origin_mm` isn't needed (on the Allen mouse atlas, volume and
  root mesh agree to within half a coarse voxel).
- `import-volumes` also applies each volume's look (window, floor, opacity
  ramp, shading, cubic interpolation against voxel-layer rings), scoped to
  its own holder. Microscopy Nodes normalizes from
  the lowest non-zero intensity, so its minimum is reset to 0 to match
  `volumes.json`'s value / (max + 1). Scene-wide render settings (engine,
  background, view transform) are left to scenes.
- Microscopy Nodes uses the x spacing for y too, so `import-volumes` (not
  `fetch-volumes`) rejects volumes whose y and x spacing differ. Fetching stays
  general: e.g. the fly template (0.519 x 1 x 0.519 µm) can still be fetched.
- Annotation *import* (Microscopy Nodes label volumes) is out of scope for now:
  `import-volumes` skips annotation entries with a message. Annotations can
  still be fetched, and the manifest format already covers them.
- Scenes have no tests of their own, like the mesh scenes; a headless render
  of a cut synthetic volume tests the helpers they are built from.

## Commits

Cadence: one small, single-purpose commit at a time. Each leaves the tests
passing, updates README / AGENTS.md alongside the code, and gets a review
of the staged diff before it is committed.

Done:

1. `info` lists every volume by name: template, annotation, and additional
   references (`volume_locations`, which replaces PR #5's `template_location`).
2. `fetch-volumes` replaces `fetch-template` / `fetch-annotation`
   (`--volumes`, `--level`; names and levels are checked before any download).
3. Fetch folder: `fetch-meshes` writes `meshes.json` + `meshes/` to
   `$BRAINBLENDER_DATA_DIR/<atlas>/` (or `-o`); scenes write to
   `$BRAINBLENDER_DATA_DIR/scenes/<scene>/`. Replaces `BRAINBLENDER_SCENES_DIR`.
4. `fetch-volumes` writes `volumes.json` to the same fetch folder: per volume,
   name, kind, zarr path, level, axes, voxel size, shape, extent and origin in mm.
5. Contrast defaults, in two commits:
   - 5a: port `default_window` (with its empty-volume error) to
     `brainblender/volume.py`, with its tests.
   - 5b: `fetch-volumes` adds `window`, `floor` and `window_level` to template /
     reference entries (`volume_window`, voxel cap); `zarr` is a direct
     dependency.
6. Import side, in four commits:
   - 6a: `import-volumes FETCH_DIR` command with a placeholder Blender script.
   - 6b: `import_volumes.py` loads templates and references with Microscopy
     Nodes and poses them in mesh space; `tests/synthetic.py` ported; a
     headless Blender test (skipped without Microscopy Nodes) and a
     `mesh.normalize` test catch axis swaps and flips.
   - 6c: each volume is shaded over its contrast window and opacity floor.
   - 6d: volumes with unequal y/x spacing are rejected before anything loads.

7. Template-cut scene, in five commits:
   - 7a: `cut.py` (cut position, kept span, camera direction, kept box) and
     `tests/test_cut.py`, with a check that the kept part and the camera end
     up on opposite sides for every axis.
   - 7b: `cut_volume` resizes a holder's own slice cube; calls along different
     axes combine.
   - 7c: `setup_volume_render` in `scene_setup.py` (Cycles, dark background,
     Standard view transform, volume step rate, preview quality).
   - 7d: `scenes/allen-mouse-template-cut/`; camera framing skips meshes
     hidden from renders; a generic cut-volume render test replaces PR #5's
     scene test.
   - 7e: cubic volume interpolation removes most ring artifacts.

8. Smaller items:
   - The pre-commit mypy hook runs `uv run mypy brainblender/` in the project
     environment; Blender-only imports are skipped.
   - Every scene render saves a `.blend` next to it (no `.blend1` backup).

Tried: the 25 µm level (`LEVEL=1`) removes nearly all remaining rings, at
about 3.5 minutes per full render (vs 1.5 at 50 µm); the scene keeps 50 µm as
its default.

Open, not planned for this PR:

- Frame the camera on the tissue rather than the kept box.
- Check the README's Microscopy Nodes version note (2.2.4+; tested with 3.1.3).

Dropped: PR #5's design doc under `docs/superpowers/specs/`.

## Known limitations carried over from PR #5

- Cuts are axis-aligned, and the scene makes a single cut.
- Cut settings are validated only after the Microscopy Nodes load.
- Microscopy Nodes' slice-cube mode isn't forced to "shader".
- Reloading a volume from the Microscopy Nodes panel undoes the intensity
  minimum reset, shifting the look slightly.
