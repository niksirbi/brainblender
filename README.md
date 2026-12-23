# brainblender
Visualise BrainGlobe atlas meshes and volumes in Blender.

I ([Niko Sirmpilatze](https://nikosirmpilatze.com)) am building this package
to aid me in creating reproducible illustrations for publications, websites and presentations related to the [BrainGlobe project](https://brainglobe.info/).
It is not intended as a general-purpose Blender add-on; check out
[BlenderBrain](https://github.com/ArtemKirsanov/BlenderBrain/tree/main)
if you are looking for that.

## Key features

- Explore [BrainGlobe atlases](https://brainglobe.info/documentation/brainglobe-atlasapi/index.html) and their region hierarchies on the command line.
- Fetch region meshes as PLY files, with configurable decimation and smoothing.
- Fetch template and annotation volumes as OME-Zarr files, up to the desired spatial resolution.
- Import meshes and volumes into Blender.
- Construct reproducible Blender scenes with camera, lighting, and render settings.

## Prerequisites and installation

### Blender

Blender must be installed separately. Download it from
[blender.org](https://www.blender.org/download/) (brainblender is tested with Blender 5.2).

You need to make the `blender` command available in your terminal.
See the [Blender docs on launching from the command line](https://docs.blender.org/manual/en/latest/advanced/command_line/launch/index.html)
for platform-specific instructions. Check it works with:

```bash
blender --version
```

If `blender` is a shell alias rather than an executable on your `PATH`,
it may work in your terminal but `brainblender import-meshes` and the [scene](#scenes) scripts won't find it.
In that case, set the `BLENDER` environment variable to the Blender executable
in your shell configuration file (e.g. `~/.zshrc` or `~/.bashrc`).
For example, on macOS:

```bash
export BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
```

### Microscopy Nodes

The [Microscopy Nodes](https://extensions.blender.org/add-ons/microscopynodes/)
extension is needed for loading volumes into Blender; you can skip this
if you are only working with meshes.

The extension can be installed from within Blender (Edit → Preferences → Get Extensions).

BrainGlobe atlases are stored as OME-Zarr 0.5 (Zarr v3),
which requires Microscopy Nodes 2.2.4 or later (Blender 4.4+).
This package is tested with Microscopy Nodes 3.1.3 on Blender 5.2.

### brainblender

Clone the repository and navigate into the folder:

```bash
git clone https://github.com/niksirbi/brainblender.git
cd brainblender
```

All CLI commands, Bash and Python scripts can be run from the root of the repository
by prepending `uv run` to each command (see examples below).
This uses [uv](https://docs.astral.sh/uv/) to automatically set up and
cache the right Python environment for you.

### Choosing where data goes

BrainGlobe stores the atlases themselves in a cache folder on your machine
(`~/.brainglobe/brainglobe-atlasapi/` by default) and brainblender reads
the data it needs from there, without copying it.

brainblender also saves the files it makes, such as processed meshes,
JSON manifests, and scene renders, to another folder on your machine.
Choose this folder's location by setting the `BRAINBLENDER_DATA_DIR` environment variable,
or leave it unset to use the default `~/brainblender-data`.
To use the same folder every time, add a line like this to your
shell configuration file (e.g. `~/.zshrc` or `~/.bashrc`):

```bash
export BRAINBLENDER_DATA_DIR="$HOME/Data/brainblender-data"
```

By default, the fetch commands write to a sub-folder named after the atlas,
e.g. `$BRAINBLENDER_DATA_DIR/eurasian_blackcap_25um/`,
and each [scene](#scenes) gets its own sub-folder under `$BRAINBLENDER_DATA_DIR/scenes/`.

## Usage

There are two ways to use `brainblender`:

- **[Step by step](#step-by-step)**: run the `brainblender` CLI commands yourself to fetch and convert the atlas components you need. Then you can import them into Blender and set up the scene manually.
- **[Scenes](#scenes)**: high-level workflows that do it all in one step: prepare atlas components, set up the Blender scene (camera, lighting) and render an image. Intended for illustrations you want to regenerate reproducibly.

Scenes use the same CLI and Blender import code as the step-by-step commands, so it helps to try those first.

## Step by step

The code snippets below use two atlases as examples—`allen_mouse_50um`
and `eurasian_blackcap_25um`—but you can substitute any atlas name from the
[BrainGlobe atlas list](https://brainglobe.info/documentation/brainglobe-atlasapi/usage/atlas-details.html).

### Explore atlas region hierarchy

Show high-level atlas information:

```bash
uv run brainblender info eurasian_blackcap_25um
```

List all regions up to 2 levels below the root:

```bash
uv run brainblender list-regions eurasian_blackcap_25um --depth 2
```

List regions below a specific parent region (other than root):

```bash
uv run brainblender list-regions allen_mouse_50um --children-of grey --depth 2
```

`--children-of` sets the region to start from (default: root),
and `--depth` sets how many levels below it to show (default: 1).
Branches that end sooner are shown down to their deepest region.
To see the whole tree, pass a large depth, e.g. `--depth 99`.

### Working with meshes

The `brainblender fetch-meshes` command fetches, decimates, smooths, and saves
region meshes as PLY files.

To fetch meshes for specific regions:

```bash
uv run brainblender fetch-meshes eurasian_blackcap_25um --regions root,HVC,RA
```

To fetch meshes for all children of a region:

```bash
uv run brainblender fetch-meshes eurasian_blackcap_25um --children-of root --depth 1
```

These commands write to a fetch folder, by default `$BRAINBLENDER_DATA_DIR/<atlas>/`
(see [Choosing where data goes](#choosing-where-data-goes)). You can override that
via `--output`. The fetch folder contains:

- `meshes.json`: a JSON file describing the meshes and how they have been processed.
- `meshes/`: a folder containing one `.ply` file per region.

Treat the fetch folder as a temporary workspace: each `fetch-meshes` call
into the same folder replaces `meshes.json`.

`--children-of` and `--depth` work as in
[`list-regions`](#explore-atlas-region-hierarchy), except that only the bottom
of the tree is fetched: the regions `--depth` levels below the parent,
plus the deepest region of any branch that ends sooner.
Together, these cover the whole parent region without overlapping.

By default, meshes with more than 100,000 faces are decimated down to that number,
and every mesh then gets 5 iterations of Taubin smoothing.
The intention is to leave light, clean meshes almost untouched
while cleaning up the dense ones.
Override these defaults with `--max-faces` (`0` turns decimation off)
and `--smooth` (`0` turns smoothing off).

Meshes are decimated in parallel, using one process per CPU core by default
(set the number of processes with the `--jobs` argument;
`--jobs 1` turns parallelisation off).

To open Blender with the fetched meshes imported:

```bash
uv run brainblender import-meshes ~/brainblender-data/eurasian_blackcap_25um
```

This imports all meshes listed in the folder's `meshes.json`, assigns material
colours from the atlas, and groups them into a collection.
So it always imports the most recent fetch; PLY files left over from earlier
fetches stay in `meshes/` but are ignored.

### Working with volumes

The template and annotation volumes of BrainGlobe atlases are
stored as OME-Zarr volumes in
[multi-scale pyramids](https://ome-zarr.readthedocs.io/en/stable/explanation/multiscale_pyramids.html),
where `s0` is the full-resolution level, and `s1`, `s2`, etc. are downsampled levels.
Some atlases also come with additional reference images (e.g. other imaging modalities), stored the same way.
`brainblender info <atlas>` lists all volumes by name, with their levels and voxel sizes.

Before you can import a volume into Blender with [Microscopy Nodes](https://extensions.blender.org/add-ons/microscopynodes/),
you need to fetch the appropriate OME-Zarr file metadata **and**
pre-download the voxel data at your desired resolutions. That second step is crucial;
otherwise Microscopy Nodes will show an empty volume.

The `fetch-volumes` command is designed to do exactly that.
For example, to fetch the Allen mouse template and annotation volumes,
starting from the coarsest available level down to (and including) level 2 (50 µm resolution):

```bash
uv run brainblender fetch-volumes allen_mouse_50um --volumes template,annotation --level 2
```

`--volumes` takes the volume names listed by `info` (default: `template`),
and `--level` applies to every listed volume (default: `0`, full resolution).

The voxel data is downloaded into BrainGlobe's own cache
(see [Choosing where data goes](#choosing-where-data-goes)), with templates under
`templates/` and annotations under `annotation-sets/`,
e.g. `templates/allen_mouse-template/<version>/template.ome.zarr`.

The command also writes a `volumes.json` to a fetch folder, by default
`$BRAINBLENDER_DATA_DIR/<atlas>/` (the same one [`fetch-meshes`](#working-with-meshes) uses);
You can override that via `--output`. For each volume, `volumes.json` records
its OME-Zarr path in BrainGlobe's cache, the `--level` to import,
and its voxel size, extent and origin in mm. The volumes themselves are not copied.
For templates and additional references, it also records a default contrast `window`
and opacity `floor` (see `brainblender/volume.py`).
As with meshes, each `fetch-volumes` call into the same folder replaces `volumes.json`.

To open Blender with the fetched volumes imported:

```bash
uv run brainblender import-volumes ~/brainblender-data/allen_mouse_50um
```

This loads each template and reference listed in `volumes.json` with Microscopy Nodes,
at the fetched level, and places it in the same space as the meshes
(1 Blender unit = 1 mm, centred on the atlas), so the two can be combined.
Each volume is shaded black to white over its contrast `window`, and is
transparent below its opacity `floor`. Annotations are skipped for now.
Volumes with different y and x voxel sizes are rejected, since Microscopy Nodes
uses one size for both.

## Scenes

The `scenes/` directory holds complete workflows, one folder per Blender scene:

- `run.sh` fetches atlas components with the `brainblender` CLI, then launches Blender with `scene.py`.
- `scene.py` runs inside Blender, sets up the scene and renders an image.

### Running a scene

```bash
bash scenes/blackcap-parcellation/run.sh
```

Available scenes:

- `blackcap-parcellation`: Eurasian blackcap regions two levels below root (major divisions and pallial subdivisions).
- `allen-mouse-parcellation`: Allen mouse grey matter regions five levels below grey, which splits the cortex into its areas (e.g. MO, SS, VIS).
- `allen-mouse-template-cut`: the Allen mouse template with its front third cut away, looking obliquely at the coronal cut face. Needs [Microscopy Nodes](#microscopy-nodes); set `LEVEL` to pick the pyramid level (default 2, 50 µm) and `PREVIEW=1` for a fast, low-quality render.
- `species-banner`: whole-brain surfaces from ten atlases of different species in rows, as a 2240x1260 banner. The rows are set in `run.sh`. Colours inspired by Figure 1 of [Friedrich et al. (2026)](https://doi.org/10.64898/2026.02.13.705755).

Each scene writes to its own folder in [your data folder](#choosing-where-data-goes), e.g.
`$BRAINBLENDER_DATA_DIR/scenes/blackcap-parcellation/`, with one sub-folder per fetched atlas
and the rendered images in `renders/`, each next to a `.blend` of its scene to reopen and tweak in Blender.
