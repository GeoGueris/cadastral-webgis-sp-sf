"""Legal and planning overlays (plans, protections, hazards) for the web map.

Reads config/overlays.yml, downloads each official layer once into
data/raw/overlays/, keeps the part inside the study district and writes one
combined layer with the same fields for every overlay:
    region, kind, label, name, law, law_url, source_layer

Also counts, per overlay, how many lots have at least half their area inside
(lines and points: lots touched), so every overlay has a validation number.

Usage: python scripts/06b_overlays.py
Output: data/outputs/overlays_web.fgb (EPSG:4326) and data/processed/<region>.gpkg
        layer analysis_overlays.
"""
import urllib.parse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import yaml

RAW = Path("data/raw/overlays")
SODA_LIMIT = 200000


def download(region, item, cfg):
    """Fetch the whole layer once (cached). GeoSampa omits the CRS: set it."""
    key = item.get("layer", item.get("dataset")).split(":")[-1]
    path = RAW / f"{region}_{key}.gpkg"
    if path.exists():
        return gpd.read_file(path)
    if item["source"] == "wfs":
        bbox = ",".join(map(str, cfg["_bounds"])) + f",EPSG:{cfg['crs_stored']}"
        url = (f"{cfg['sources']['wfs']}?service=WFS&version=2.0.0&request=GetFeature"
               f"&typeNames={item['layer']}&bbox={bbox}")
        gdf = gpd.read_file(url)
        gdf = gdf.set_crs(cfg["crs_stored"]) if gdf.crs is None else gdf
    else:
        q = urllib.parse.urlencode({"$limit": SODA_LIMIT})
        gdf = gpd.read_file(f"{cfg['sources']['portal']}/resource/{item['dataset']}.geojson?{q}")
    RAW.mkdir(parents=True, exist_ok=True)
    gdf.to_file(path, driver="GPKG")
    return gdf


def field_or_text(gdf, spec):
    """'nm_local' -> that column; "'Fixed text'" -> the text;
    '{a} -> {b}' -> filled from columns a and b."""
    if spec.startswith("'"):
        return pd.Series(spec.strip("'"), index=gdf.index)
    if "{" in spec:
        return gdf.apply(lambda r: spec.format(**r.to_dict()), axis=1)
    return gdf[spec].astype(str)


def first_url(series):
    """Some DataSF link fields arrive as {'url': '...'}: keep the URL only.
    The closing quote ends it; braces can be part of the URL ({GUID})."""
    found = series.astype(str).str.extract(r"(https?://[^'\"\s]+)")[0]
    return found.fillna("")


def build(region):
    cfg = yaml.safe_load(Path(f"config/{region}.yml").read_text())
    items = yaml.safe_load(Path("config/overlays.yml").read_text())[region]
    boundary = gpd.read_file(f"data/raw/{region}.gpkg", layer="raw_boundary")
    if boundary.crs is None:
        boundary = boundary.set_crs(cfg["crs_stored"])
    boundary = boundary.to_crs(cfg["crs_measure"])
    cfg["_bounds"] = boundary.to_crs(cfg["crs_stored"]).total_bounds
    lots = gpd.read_file(f"data/processed/{region}.gpkg", layer="analysis_parcels")
    lots = lots.to_crs(cfg["crs_measure"])
    lot_area = lots.area

    parts = []
    for item in items:
        gdf = download(region, item, cfg)
        if item.get("query"):
            gdf = gdf.query(item["query"], engine="python")
        gdf = gdf.to_crs(cfg["crs_measure"])
        gdf["geometry"] = gdf.make_valid()
        gdf = gdf.clip(boundary)  # keep only what falls in the district
        gdf = gdf[~gdf.is_empty]
        # clipping can leave stray pieces of another type (a polygon cut to a line)
        main_type = gdf.geom_type.str.replace("Multi", "").mode()[0]
        gdf = gdf[gdf.geom_type.str.replace("Multi", "") == main_type]
        if gdf.empty:
            print(f"{region} {item['kind']}: nothing inside the district")
            continue
        url = (first_url(gdf[item["law_url_field"]])
               if item.get("law_url_field") in gdf else
               pd.Series(item.get("law_url", ""), index=gdf.index))
        law = pd.Series(item["law"], index=gdf.index)
        if item.get("law_detail_field") in gdf:  # e.g. the resolution number
            detail = gdf[item["law_detail_field"]].fillna("").astype(str)
            law = law.where(detail.eq(""), law + ": " + detail)
        out = gpd.GeoDataFrame({
            "region": region, "kind": item["kind"], "label": item["label"],
            "name": field_or_text(gdf, item["name"]).str.slice(0, 120),
            "law": law, "law_url": url,
            "source_layer": item.get("layer", item.get("dataset")),
        }, geometry=gdf.geometry, crs=gdf.crs)

        # Validation: lots affected. Areas: >= 50% of the lot inside; lines and
        # points: lots touched (a street plan affects the lots along it).
        union = out.union_all()
        if out.geom_type.str.contains("Polygon").all():
            share = lots.intersection(union).area / lot_area
            n = int((share >= 0.5).sum())
            how = ">=50% inside"
        elif out.geom_type.str.contains("Line").all():
            # a street plan affects lots it actually crosses, not ones it grazes
            n = int((lots.intersection(union).length > 1).sum())
            how = "crossed by more than 1 m"
        else:
            n = int(lots.intersects(union).sum())
            how = "containing a point"
        print(f"{region} {item['kind']}: {len(out)} features, {n} lots {how}")
        parts.append(out)
    return pd.concat(parts, ignore_index=True)


def main():
    web = []
    for region in ("sp", "sf"):
        ov = build(region)
        # areas, lines and points in one layer: declare a generic geometry type
        ov.to_file(f"data/processed/{region}.gpkg", layer="analysis_overlays",
                   driver="GPKG", geometry_type="Unknown")
        web.append(ov.to_crs(4326))
    web = gpd.GeoDataFrame(pd.concat(web, ignore_index=True), crs=4326)
    out = Path("data/outputs/overlays_web.fgb")
    web.to_file(out, driver="FlatGeobuf", geometry_type="Unknown")
    print(f"{len(web)} overlay features -> {out}")
    print(web.groupby(["region", "kind"]).size().to_string())


if __name__ == "__main__":
    main()
