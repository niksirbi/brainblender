"""Import brainblender volumes into Blender.

Run with: blender --python import_volumes.py -- <fetch_dir>
"""

import json
import sys
from pathlib import Path


def import_volumes(fetch_dir: Path) -> None:
    """Import the intensity volumes listed in a fetch folder's volumes.json.

    The folder is written by `brainblender fetch-volumes`. Annotations are
    skipped: importing them is not supported yet.
    """
    manifest = json.loads((fetch_dir / "volumes.json").read_text())
    for volume in manifest["volumes"]:
        if volume["kind"] == "annotation":
            print(f"Skipping {volume['name']}: annotation import is not supported")
            continue
        # Placeholder until volumes are loaded with Microscopy Nodes
        print(f"{volume['name']} ({volume['level']}): loading not implemented yet")


if __name__ == "__main__":
    argv = sys.argv
    # Blender passes everything after '--' as script args
    script_args = argv[argv.index("--") + 1 :] if "--" in argv else []

    if not script_args:
        print("Usage: blender --python import_volumes.py -- <fetch_dir>")
        sys.exit(1)

    fetch_dir = Path(script_args[0])
    if not (fetch_dir / "volumes.json").exists():
        print(f"Error: No volumes.json found in {fetch_dir}")
        sys.exit(1)

    import_volumes(fetch_dir)
