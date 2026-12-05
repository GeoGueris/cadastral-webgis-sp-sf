"""Download raw boundary and parcels for one region (SP for now).

Usage: python scripts/01_download.py --region sp
"""
import argparse
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import yaml

EXPECTED_PARCELS = {"sp": 7094}  # from study-area research, 2026-12-05


def wfs_url(base, layer, bbox=None, crs=None):
    """Build a WFS 2.0 GetFeature URL, optionally limited to a bbox."""
    url = f"{base}?service=WFS&version=2.0.0&request=GetFeature&typeNames={layer}"
    if bbox is not None:
        minx, miny, maxx, maxy = bbox
        url += f"&bbox={minx},{miny},{maxx},{maxy},EPSG:{crs}"
    return url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=["sp"])
    region = parser.parse_args().region

    cfg = yaml.safe_load(Path(f"config/{region}.yml").read_text())
    crs = cfg["crs_stored"]
    out = Path(f"data/raw/{region}.gpkg")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # 1. Boundary: all districts, keep the one we want
    b = cfg["boundary"]
    districts = gpd.read_file(wfs_url(cfg["sources"]["wfs"], b["layer"]))
    if districts.crs is None:          # GeoSampa WFS omits the CRS
        districts = districts.set_crs(crs)
    boundary = districts[districts[b["filter_attr"]].str.upper() == b["filter_value"]]
    assert len(boundary) == 1, f"Expected 1 boundary, got {len(boundary)}"

    # 2. Parcels: ask only for the boundary's bbox, then keep those inside
    url = wfs_url(cfg["sources"]["wfs"], cfg["sources"]["parcels_layer"],
                  bbox=boundary.total_bounds, crs=crs)
    parcels = gpd.read_file(url)
    if parcels.crs is None:
        parcels = parcels.set_crs(crs)
    inside = parcels.representative_point().within(boundary.geometry.iloc[0])
    parcels = parcels[inside]

    # 3. Save raw layers (source CRS kept)
    boundary.to_file(out, layer="raw_boundary", driver="GPKG")
    parcels.to_file(out, layer="raw_parcels", driver="GPKG")

    # 4. Metadata (one row per layer)
    meta = pd.DataFrame([
        {"dataset_id": f"{region}_boundary", "source": b["layer"],
         "url": cfg["sources"]["wfs"], "download_date": now,
         "crs_original": "none declared", "crs_stored": crs,
         "n_features": len(boundary)},
        {"dataset_id": f"{region}_parcels", "source": cfg["sources"]["parcels_layer"],
         "url": cfg["sources"]["wfs"], "download_date": now,
         "crs_original": "none declared", "crs_stored": crs,
         "n_features": len(parcels)},
    ])
    pyogrio.write_dataframe(meta, out, layer="meta_datasets")

    # 5. Validation: parcel count vs research figure
    expected = EXPECTED_PARCELS[region]
    diff = (len(parcels) - expected) / expected * 100
    print(f"Parcels: {len(parcels)} | expected ~{expected} | diff {diff:+.1f}%")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
