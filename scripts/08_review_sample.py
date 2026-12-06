"""Draw a stratified random sample of lots for human review (thematic accuracy).

For each region and each map class (far_class), draw up to N lots at random
(fixed seed, so the sample is reproducible). Classes with fewer than N lots
are reviewed in full. The reviewer opens the file in QGIS over satellite
imagery and fills, for each lot:
    review_class : right / wrong / unsure  (is the map class plausible?)
    review_use   : right / wrong / unsure  (does use_group match what is there?)
    note         : free text
Then run scripts/09_review_accuracy.py.

Dropped alternative: reviewing every lot (14k lots, weeks of work) or only
the odd-looking ones (biased: it measures errors where we already looked).

Usage: python scripts/08_review_sample.py --n 25
Output: data/qa/review_sample.gpkg (layers review_sp, review_sf). Never
overwritten once it exists, so a review in progress is safe.
"""
import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd

SEED = 20261206
OUT = Path("data/qa/review_sample.gpkg")


def sample(region, n):
    df = gpd.read_file(f"data/processed/{region}.gpkg", layer="analysis_parcels")
    parts = [g.sample(min(n, len(g)), random_state=SEED)
             for _, g in df.groupby("far_class")]
    s = pd.concat(parts)
    point = s.geometry.representative_point().to_crs(4326)  # inside the lot
    s = s.assign(
        region=region,
        lat=point.y.round(6), lng=point.x.round(6),
        gmaps_url="https://www.google.com/maps?q=" + point.y.round(6).astype(str)
                  + "," + point.x.round(6).astype(str),
        review_class="", review_use="", note="",
    )
    cols = ["region", "parcel_id", "far_class", "use_group", "land_use", "zone_code",
            "far", "far_max", "far_max_source", "lat", "lng", "gmaps_url",
            "review_class", "review_use", "note"]
    print(f"{region}: {len(s)} lots to review")
    print(s["far_class"].value_counts().to_string())
    geom = s.geometry.name  # "geom" or "geometry", depending on the reader
    return gpd.GeoDataFrame(s[cols + [geom]], geometry=geom, crs=df.crs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=25, help="lots per class and region")
    n = parser.parse_args().n
    if OUT.exists():
        print(f"{OUT} already exists, not overwritten (your review is safe)")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for region in ("sp", "sf"):
        sample(region, n).to_file(OUT, layer=f"review_{region}", driver="GPKG")
    print(f"-> {OUT}. In QGIS: add an XYZ satellite layer under it, edit the "
          "review_* fields, save.")


if __name__ == "__main__":
    main()
