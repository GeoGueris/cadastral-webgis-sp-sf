"""Turn the web layer into one PMTiles file for the static map.

    data/outputs/parcels_web.fgb -> web/data/parcels.pmtiles

Needs tippecanoe and pmtiles (conda-forge, see environment.yml).
Usage: python scripts/07_tiles.py
"""
import json
import shutil
import subprocess
from pathlib import Path

import pyogrio

SRC = Path("data/outputs/parcels_web.fgb")
OUT = Path("web/data/parcels.pmtiles")

for tool in ("tippecanoe", "pmtiles"):
    assert shutil.which(tool), f"{tool} not found: conda install -c conda-forge {tool}"

OUT.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "tippecanoe", "-o", str(OUT), "--force",
    "-l", "parcels",            # layer name used by web/index.html
    "-Z", "11", "-z", "16",     # city view to lot view; z16 ~ 2 m pixel, enough for lots
    "--no-feature-limit", "--no-tile-size-limit",  # small dataset: never drop lots
    "--detect-shared-borders",  # simplify neighbours the same way (no slivers)
    str(SRC),
], check=True)

# Validation: tippecanoe's tilestats must count every lot of the input
meta = json.loads(subprocess.run(["pmtiles", "show", "--metadata", str(OUT)],
                                 capture_output=True, text=True, check=True).stdout)
n_tiles = meta["tilestats"]["layers"][0]["count"]
n_input = pyogrio.read_info(SRC)["features"]
print(f"features in tiles: {n_tiles} | input lots: {n_input}")
assert n_tiles == n_input, "some lots were dropped from the tiles"
print(f"{OUT}: {OUT.stat().st_size / 1e6:.1f} MB")
