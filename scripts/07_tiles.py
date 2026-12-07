"""Turn the web layer into one PMTiles file for the static map.

    data/outputs/parcels_web.fgb  -> layer "parcels"
    data/outputs/overlays_web.fgb -> layer "overlays" (06b_overlays.py)
    both into web/data/parcels.pmtiles

Needs tippecanoe and pmtiles (conda-forge, see environment.yml).
Usage: python scripts/07_tiles.py
"""
import json
import shutil
import subprocess
from pathlib import Path

import pyogrio

SRC = Path("data/outputs/parcels_web.fgb")
OVERLAYS = Path("data/outputs/overlays_web.fgb")
OUT = Path("web/data/parcels.pmtiles")

assert OVERLAYS.exists(), "run scripts/06b_overlays.py first"
for tool in ("tippecanoe", "pmtiles"):
    assert shutil.which(tool), f"{tool} not found: conda install -c conda-forge {tool}"

OUT.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "tippecanoe", "-o", str(OUT), "--force",
    "-L", f"parcels:{SRC}",     # layer names used by web/index.html
    "-L", f"overlays:{OVERLAYS}",
    "-Z", "11", "-z", "16",     # city view to lot view; z16 ~ 2 m pixel, enough for lots
    "--no-feature-limit", "--no-tile-size-limit",  # small dataset: never drop lots
    "--detect-shared-borders",  # simplify neighbours the same way (no slivers)
], check=True)

# Validation: tippecanoe's tilestats must count every lot of the input
meta = json.loads(subprocess.run(["pmtiles", "show", "--metadata", str(OUT)],
                                 capture_output=True, text=True, check=True).stdout)
counts = {lyr["layer"]: lyr["count"] for lyr in meta["tilestats"]["layers"]}
for name, src in [("parcels", SRC), ("overlays", OVERLAYS)]:
    n_input = pyogrio.read_info(src)["features"]
    print(f"{name}: features in tiles {counts.get(name)} | input {n_input}")
    assert counts.get(name) == n_input, f"some {name} were dropped from the tiles"
print(f"{OUT}: {OUT.stat().st_size / 1e6:.1f} MB")
