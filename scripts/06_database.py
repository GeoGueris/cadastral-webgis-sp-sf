"""Build the final GeoPackages (see docs/schema.md).

    data/processed/<region>.gpkg : meta_datasets, analysis_parcels, publish_parcels
    data/outputs/parcels_web.fgb : both cities, publish columns, EPSG:4326

Usage: python scripts/06_database.py
"""
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

# Metadata the sources do not deliver in machine-readable form.
# Checked 2026-12-06. "not stated" is written when the source is silent.
SOURCES = {
    "sp": [
        dict(dataset_id="sp_boundary", title="Distrito municipal (Cambuci)",
             source="GeoSampa WFS geoportal:distrito_municipal",
             license="CC BY-SA (GeoSampa footer: SMUL-PMSP-PRODAM)",
             scale_or_resolution="not stated", quality_level="N2",
             quality_report="area 3.924 km2 = official district area"),
        dict(dataset_id="sp_parcels", title="Lotes (lote_cidadao)",
             source="GeoSampa WFS geoportal:lote_cidadao",
             license="CC BY-SA (GeoSampa footer: SMUL-PMSP-PRODAM)",
             scale_or_resolution="cadastral, not stated", quality_level="N3",
             quality_report="7,097 lots vs 7,094 expected; topology fixed with make_valid"),
        dict(dataset_id="sp_fiscal", title="Cadastro fiscal do IPTU",
             source="GeoSampa download > Cadastro > IPTU (bulk CSV)",
             license="CC BY-SA (GeoSampa footer); access per Decreto 56.701/2015",
             scale_or_resolution="attribute table", quality_level="N3",
             quality_report="see 03_join output in docs/decisions.md"),
        dict(dataset_id="sp_zoning", title="Zoneamento (Lei 18.081/2024) + OUC Bairros do "
             "Tamanduatei (Lei 18.079/2024)",
             source="GeoSampa WFS perimetro_zona_lei_18081_24, oucbt_perimetro, "
             "oucbt_parametro_urbanistico_quadra",
             license="CC BY-SA (GeoSampa footer: SMUL-PMSP-PRODAM)",
             scale_or_resolution="not stated", quality_level="N3",
             quality_report="largest-overlap join; split lots counted in 04 output"),
    ],
    "sf": [
        dict(dataset_id="sf_boundary", title="Analysis Neighborhoods (Mission)",
             source="DataSF j2bu-swwd", license="ODC PDDL (DataSF default)",
             scale_or_resolution="not stated", quality_level="N3", quality_report=""),
        dict(dataset_id="sf_parcels", title="Parcels - Active and Retired",
             source="DataSF acdm-wktn", license="ODC PDDL (DataSF default)",
             scale_or_resolution="cadastral, not stated", quality_level="N3",
             quality_report="12,169 records = 7,292 physical lots"),
        dict(dataset_id="sf_fiscal", title="Assessor Historical Secured Property Tax Rolls",
             source="DataSF wv5m-vpq2", license="ODC PDDL (DataSF default)",
             scale_or_resolution="attribute table", quality_level="N3",
             quality_report="roll lot area within 10% of polygon in 96.9% of lots"),
        dict(dataset_id="sf_zoning", title="Zoning Districts + Height and Bulk Districts",
             source="DataSF 3i4a-hu95, h9wh-cg3m", license="ODC PDDL (DataSF default)",
             scale_or_resolution="not stated", quality_level="N3",
             quality_report="compared with zoning on the tax roll (see 04 output)"),
    ],
}

ANALYSIS = ["parcel_id", "qa_guess", "n_units", "land_use", "use_group", "lot_area_m2",
            "area_geom_m2", "built_area_m2", "n_stories", "year_built", "far", "zone_code",
            "height_district", "ouc_perimeter", "far_basic", "far_max", "far_max_source",
            "residential_exempt", "far_review", "far_ratio", "far_class", "fiscal_year",
            "land_value_m2_brl", "land_value_usd", "improvement_value_usd"]
PUBLISH = ["region", "parcel_id", "qa_guess", "n_units", "use_group", "area_geom_m2",
           "built_area_m2", "far", "zone_code", "far_max", "far_max_source",
           "residential_exempt", "far_ratio", "far_class", "lat", "lng"]


def build(region):
    df = gpd.read_file(f"data/staging/{region}.gpkg", layer="stg_parcels_indicator")
    units = "n_iptu_units" if region == "sp" else "n_roll_records"
    df["n_units"] = df.get(units)
    for col in ANALYSIS:          # columns that exist in only one city
        if col not in df:
            df[col] = None
    analysis = df[ANALYSIS + ["geometry"]].rename_geometry("geom")
    assert analysis["parcel_id"].is_unique, "parcel_id must be a primary key"

    # Metadata: rows written by 01_download (url, dates, CRS) + the table above
    raw_meta = pyogrio.read_dataframe(f"data/raw/{region}.gpkg", layer="meta_datasets")
    fiscal = pyogrio.read_dataframe(f"data/staging/{region}.gpkg", layer="meta_fiscal")
    meta = pd.DataFrame(SOURCES[region]).merge(
        pd.concat([raw_meta, fiscal]).drop(columns=["source"], errors="ignore"),
        on="dataset_id", how="left")
    meta["lineage"] = meta["lineage"].fillna("scripts/01_download.py to 05_indicator.py")

    out = Path(f"data/processed/{region}.gpkg")
    out.parent.mkdir(parents=True, exist_ok=True)
    analysis.to_file(out, layer="analysis_parcels", driver="GPKG")
    pyogrio.write_dataframe(meta, out, layer="meta_datasets")

    # Lot "center" for the popup: a point guaranteed inside the polygon.
    # Dropped: the centroid, which falls outside L-shaped or curved lots.
    inside = analysis.geometry.representative_point().to_crs(4326)
    analysis_pub = analysis.assign(region=region, lat=inside.y.round(6), lng=inside.x.round(6))
    publish = analysis_pub.to_crs(4326)[PUBLISH + ["geom"]]
    publish.to_file(out, layer="publish_parcels", driver="GPKG")
    print(f"{region}: {len(analysis)} lots, {len(meta)} metadata rows -> {out}")
    return publish


def main():
    web = pd.concat([build("sp"), build("sf")], ignore_index=True)
    web = gpd.GeoDataFrame(web, geometry="geom", crs=4326)
    # Privacy check: nothing that identifies people or prices reaches the web
    banned = [c for c in web if any(k in c for k in ("value", "street", "house", "address"))]
    assert not banned, f"non-public columns in web layer: {banned}"
    out = Path("data/outputs/parcels_web.fgb")
    web.to_file(out, driver="FlatGeobuf")
    print(f"web layer: {len(web)} lots -> {out}")


if __name__ == "__main__":
    main()
