"""Download raw boundary and parcels for one region.

Usage: python scripts/01_download.py --region sp
       python scripts/01_download.py --region sf
"""
import argparse
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import yaml

# from study-area research, 2026-12-05 (SF: data_as_of 2026-10-01)
EXPECTED = {
    "sp": {"records": 7094},
    "sf": {"records": 12169, "physical_lots": 7292},
}
SODA_LIMIT = 200000  # Socrata returns only 1,000 rows unless told otherwise


def wfs_url(base, layer, bbox=None, crs=None):
    """Build a WFS 2.0 GetFeature URL, optionally limited to a bbox."""
    url = f"{base}?service=WFS&version=2.0.0&request=GetFeature&typeNames={layer}"
    if bbox is not None:
        minx, miny, maxx, maxy = bbox
        url += f"&bbox={minx},{miny},{maxx},{maxy},EPSG:{crs}"
    return url


def soda_url(portal, dataset, where):
    """Build a Socrata (DataSF) GeoJSON URL with a filter and a high row limit."""
    query = urllib.parse.urlencode({"$where": where, "$limit": SODA_LIMIT})
    return f"{portal}/resource/{dataset}.geojson?{query}"


def download_sp(cfg):
    """GeoSampa WFS: spatial filter, CRS not declared by the server."""
    crs = cfg["crs_stored"]
    b = cfg["boundary"]
    districts = gpd.read_file(wfs_url(cfg["sources"]["wfs"], b["layer"]))
    if districts.crs is None:          # GeoSampa WFS omits the CRS
        districts = districts.set_crs(crs)
    boundary = districts[districts[b["filter_attr"]].str.upper() == b["filter_value"]]
    assert len(boundary) == 1, f"Expected 1 boundary, got {len(boundary)}"

    # ask only for the boundary's bbox, then keep parcels whose inner point is inside
    url = wfs_url(cfg["sources"]["wfs"], cfg["sources"]["parcels_layer"],
                  bbox=boundary.total_bounds, crs=crs)
    parcels = gpd.read_file(url)
    if parcels.crs is None:
        parcels = parcels.set_crs(crs)
    inside = parcels.representative_point().within(boundary.geometry.iloc[0])
    parcels = parcels[inside]

    info = {"url": cfg["sources"]["wfs"], "crs_original": "none declared",
            "source_boundary": b["layer"], "source_parcels": cfg["sources"]["parcels_layer"]}
    return boundary, parcels, info


def download_sf(cfg):
    """DataSF Socrata API: attribute filter, GeoJSON in EPSG:4326."""
    portal = cfg["sources"]["portal"]
    b = cfg["boundary"]
    boundary = gpd.read_file(
        soda_url(portal, b["dataset"], f"{b['filter_attr']} = '{b['filter_value']}'"))
    assert len(boundary) == 1, f"Expected 1 boundary, got {len(boundary)}"

    parcels = gpd.read_file(soda_url(
        portal, cfg["sources"]["parcels"], f"analysis_neighborhood = '{b['filter_value']}'"))
    assert len(parcels) < SODA_LIMIT, "row limit reached: data may be truncated"

    # active and retired parcels come together; keep active, but count the retired
    active = parcels["active"].astype(str).str.lower() == "true"
    print(f"retired parcels dropped: {(~active).sum()}")
    parcels = parcels[active]

    info = {"url": portal, "crs_original": "EPSG:4326 (GeoJSON)",
            "source_boundary": b["dataset"], "source_parcels": cfg["sources"]["parcels"]}
    return boundary, parcels, info


DOWNLOADERS = {"sp": download_sp, "sf": download_sf}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=list(DOWNLOADERS))
    region = parser.parse_args().region

    cfg = yaml.safe_load(Path(f"config/{region}.yml").read_text())
    out = Path(f"data/raw/{region}.gpkg")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # 1-2. Region-specific download
    boundary, parcels, info = DOWNLOADERS[region](cfg)

    # 3. Save raw layers (source CRS kept)
    boundary.to_file(out, layer="raw_boundary", driver="GPKG")
    parcels.to_file(out, layer="raw_parcels", driver="GPKG")

    # 4. Metadata (one row per layer)
    common = {"url": info["url"], "download_date": now,
              "crs_original": info["crs_original"], "crs_stored": cfg["crs_stored"]}
    meta = pd.DataFrame([
        {"dataset_id": f"{region}_boundary", "source": info["source_boundary"],
         "n_features": len(boundary), **common},
        {"dataset_id": f"{region}_parcels", "source": info["source_parcels"],
         "n_features": len(parcels), **common},
    ])
    pyogrio.write_dataframe(meta, out, layer="meta_datasets")

    # 5. Validation against research figures
    exp = EXPECTED[region]
    diff = (len(parcels) - exp["records"]) / exp["records"] * 100
    print(f"Records: {len(parcels)} | expected ~{exp['records']} | diff {diff:+.1f}%")
    if "physical_lots" in exp:
        n_lots = parcels["mapblklot"].nunique()
        print(f"Physical lots (mapblklot): {n_lots} | expected ~{exp['physical_lots']}")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
