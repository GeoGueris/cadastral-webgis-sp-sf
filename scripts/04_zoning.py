"""Attach zoning to every lot and look up the permitted FAR.

SP: zone (Lei 16.402/2016 as revised by Lei 18.081/2024) + OUC Bairros do
    Tamanduatei block parameters (Lei 18.079/2024), which override the zone
    CA maximo where they exist.
SF: zoning district + height and bulk district -> Planning Code Table 124
    (and Table 210.3 for PDR).

Usage: python scripts/04_zoning.py --region sp
       python scripts/04_zoning.py --region sf

Output: data/staging/<region>.gpkg, layer stg_parcels_zoning.
"""
import argparse
import re
import urllib.parse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

RAW = Path("data/raw/zoning")
SODA_LIMIT = 200000


def cached(path, download):
    """Download once into data/raw/zoning; later runs reuse the file."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        gdf = download()
        assert len(gdf) > 0, f"empty download for {path.name}"
        gdf.to_file(path, driver="GPKG")
    return gpd.read_file(path)


def largest_overlap(lots, zones, cols, crs, prefix):
    """For each lot, the zone that covers most of its area.
    Dropped alternative: representative point, which picks an arbitrary zone
    when a lot is split by a zone border."""
    lots_m = lots[["parcel_id", "geometry"]].to_crs(crs)
    zones_m = zones[cols + ["geometry"]].to_crs(crs)
    zones_m["geometry"] = zones_m.make_valid()
    inter = gpd.overlay(lots_m, zones_m, how="intersection", keep_geom_type=True)
    inter["a"] = inter.area
    # Several zone polygons with the same attributes count together (a lot
    # covered 42% + 23% + 10% by three "CA 2" blocks is 75% "CA 2").
    parts = inter.groupby(["parcel_id"] + cols, dropna=False)["a"].sum().reset_index()
    best = parts.sort_values("a", ascending=False).drop_duplicates("parcel_id")
    best = best.set_index("parcel_id")
    lot_area = lots_m.set_index("parcel_id").area
    best[f"{prefix}_share"] = (best["a"] / lot_area.reindex(best.index)).round(2)
    split = (best[f"{prefix}_share"] < 0.9).sum()
    print(f"{prefix}: {len(best)} of {len(lots)} lots matched; {split} split (<90%)")
    return best[cols + [f"{prefix}_share"]]


def first_number(text):
    """'1,5' / '4' / 'CA 2,0' -> float; None if no number."""
    m = re.search(r"\d+(?:[.,]\d+)?", str(text))
    return float(m.group().replace(",", ".")) if m else np.nan


# ---------- SP ----------
def wfs(base, layer, bbox, crs):
    minx, miny, maxx, maxy = bbox
    return (f"{base}?service=WFS&version=2.0.0&request=GetFeature&typeNames={layer}"
            f"&bbox={minx},{miny},{maxx},{maxy},EPSG:{crs}")


def sp_layer(cfg, name, bbox):
    def download():
        g = gpd.read_file(wfs(cfg["sources"]["wfs"], cfg["zoning"][name], bbox,
                              cfg["crs_stored"]))
        return g.set_crs(cfg["crs_stored"]) if g.crs is None else g
    return cached(RAW / f"sp_{name}.gpkg", download)


def zoning_sp(cfg, lots):
    crs = cfg["crs_measure"]
    bbox = lots.to_crs(cfg["crs_stored"]).total_bounds
    z = cfg["zoning"]

    zones = sp_layer(cfg, "zones", bbox)
    zj = largest_overlap(lots, zones, [z["zone_field"]], crs, "zone")
    zj = zj.rename(columns={z["zone_field"]: "zone_code"})

    ouc = sp_layer(cfg, "ouc_blocks", bbox)
    oj = largest_overlap(lots, ouc, [z["ouc_type_field"], z["ouc_ca_field"]], crs, "ouc")
    oj = oj.rename(columns={z["ouc_type_field"]: "ouc_block_type",
                            z["ouc_ca_field"]: "ouc_ca_max_text"})

    per = sp_layer(cfg, "ouc_perimeter", bbox)
    per = per[per[z["ouc_perimeter_type_field"]] == "Perímetro"]  # drop sectors
    pj = largest_overlap(lots, per, [z["ouc_perimeter_field"]], crs, "ouc_perimeter")
    pj = pj.rename(columns={z["ouc_perimeter_field"]: "ouc_perimeter"})

    out = lots.join(zj, on="parcel_id").join(oj, on="parcel_id").join(pj, on="parcel_id")

    # 1. Zone table (Quadro 3, Lei 18.081/2024). Expandido follows it (art. 2,
    #    par. 2 of Lei 18.079/2024 gives that perimeter no CA of its own).
    table = pd.read_csv("config/sp_far_limits.csv")
    out = out.merge(table[["zone_code", "far_basic", "far_max"]], on="zone_code",
                    how="left")
    zeis3 = out["zone_code"].eq("ZEIS-3")
    lot_area = out["lot_area_m2"].fillna(out["area_geom_m2"])
    out.loc[zeis3 & (lot_area < 500), "far_max"] = 2.0  # Quadro 3, note (g)

    # 2. Adesao: the OUC block CA max overrides the zone (bought with CEPAC).
    #    ZEIS keep their own rule (art. 13). 'NA' text -> NaN.
    out["ouc_ca_max"] = out["ouc_ca_max_text"].map(first_number)
    adesao = out["ouc_perimeter"].eq("Adesão")
    use_ouc = adesao & ~zeis3 & out["ouc_ca_max"].notna() & out["ouc_share"].ge(0.5)
    out["far_max"] = out["ouc_ca_max"].where(use_ouc, out["far_max"])
    out["far_max_source"] = np.select(
        [use_ouc, out["far_max"].notna()],
        ["OUC block (Lei 18.079/2024)", "zone (Lei 18.081/2024, Quadro 3)"], None)

    # 3. Cases the simple rule cannot settle: flag, do not guess.
    #    Adesao lots without a block CA (parks, proposed green areas), ZOE
    #    (rule set case by case), and the art. 11 / art. 21 exceptions
    #    (avenue frontage strips, station surroundings), not modelled here.
    out["far_review"] = (adesao & ~zeis3 & ~use_ouc) | out["zone_code"].eq("ZOE")
    out["residential_exempt"] = False  # SP CA counts every use
    print(f"permitted FAR source: {pd.Series(out['far_max_source']).value_counts().to_dict()}")
    print(f"flagged for review: {out['far_review'].sum()}")
    unknown = out.loc[out["zone_code"].notna() & out["far_max"].isna(), "zone_code"]
    print("zones without permitted FAR:", unknown.value_counts().to_dict())
    return out


# ---------- SF ----------
def soda(cfg, key):
    portal, ds = cfg["sources"]["portal"], cfg["sources"][key]
    def download():
        q = urllib.parse.urlencode({"$limit": SODA_LIMIT})
        return gpd.read_file(f"{portal}/resource/{ds}.geojson?{q}")
    return cached(RAW / f"sf_{key}.gpkg", download)


def height_ft(code):
    """'40-X' -> 40; '85//120-R-4' -> 85 (base height); 'OS' -> NaN."""
    m = re.match(r"\s*(\d+)", str(code))
    return float(m.group(1)) if m else np.nan


def far_by_height(h, district):
    """Table 124 mixed-use rows / Table 210.3 PDR, by height district (ft)."""
    if np.isnan(h):
        return np.nan
    for limit, far in [(50, 3.0), (65, 4.0), (80, 5.0), (86, 6.0)]:
        if h < limit:
            return far
    return 6.0 if district == "SALI" else 7.5


def zoning_sf(cfg, lots):
    crs = cfg["crs_measure"]
    zones = soda(cfg, "zoning")
    heights = soda(cfg, "height_bulk")
    zj = largest_overlap(lots, zones, ["zoning"], crs, "zone")
    hj = largest_overlap(lots, heights, ["height"], crs, "height")
    out = lots.join(zj.rename(columns={"zoning": "zone_code"}), on="parcel_id")
    out = out.join(hj.rename(columns={"height": "height_district"}), on="parcel_id")
    out["height_ft"] = out["height_district"].map(height_ft)

    table = pd.read_csv("config/sf_far_limits.csv")
    out = out.merge(table[["zoning", "far_basic", "height_tiers", "residential_exempt"]],
                    left_on="zone_code", right_on="zoning", how="left").drop(columns="zoning")
    tiers = out["height_tiers"].fillna(False).astype(bool)
    out.loc[tiers, "far_basic"] = [far_by_height(h, z) for h, z in
                                   zip(out.loc[tiers, "height_ft"], out.loc[tiers, "zone_code"])]
    # In SF the Table 124 value is the cap itself (no CA basico/maximo split)
    out["far_max"] = out["far_basic"]
    out["far_max_source"] = np.where(out["far_max"].notna(), "Planning Code Sec. 124 / 210.3",
                                     None)
    out = out.drop(columns="height_tiers")

    # Validation: zoning layer vs the zoning code on the parcel layer and on
    # the tax roll (independent records). Codes are written differently
    # ("RH2" vs "RH-2"), so compare without hyphens and spaces.
    norm = lambda s: s.astype(str).str.upper().str.replace(r"[-\s]", "", regex=True)
    for col in ["zoning_code", "zoning_roll"]:
        if col in out:
            both = out[out[col].notna() & out["zone_code"].notna()]
            # the parcel layer writes "NCT" for the named NCTs (NCT-MISSION...):
            # a generic code that starts the detailed one counts as a match
            a, b = norm(both[col]), norm(both["zone_code"])
            same = pd.Series([y.startswith(x) for x, y in zip(a, b)], index=both.index)
            print(f"zoning layer = {col}: {same.sum()} of {len(both)} ({same.mean():.1%})")
    unknown = out.loc[out["zone_code"].notna() & out["far_max"].isna(), "zone_code"]
    print("zones without permitted FAR:", unknown.value_counts().to_dict())
    return out


ZONERS = {"sp": zoning_sp, "sf": zoning_sf}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=list(ZONERS))
    region = parser.parse_args().region
    cfg = yaml.safe_load(Path(f"config/{region}.yml").read_text())

    lots = gpd.read_file(f"data/staging/{region}.gpkg", layer="stg_parcels_fiscal")
    out = ZONERS[region](cfg, lots)
    assert len(out) == len(lots), "a join duplicated lots"
    out = gpd.GeoDataFrame(out, geometry="geometry", crs=lots.crs)

    print(out["zone_code"].value_counts(dropna=False).to_string())
    print(out["far_max"].describe().round(2).to_string())
    dest = Path(f"data/staging/{region}.gpkg")
    out.to_file(dest, layer="stg_parcels_zoning", driver="GPKG")
    print(f"{len(out)} lots, {out['far_max'].notna().sum()} with permitted FAR -> {dest}")


if __name__ == "__main__":
    main()
