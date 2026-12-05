"""Clean raw parcels into a staging layer + a QA review layer.

Usage: python scripts/02_clean.py --region sp
       python scripts/02_clean.py --region sf
"""
import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

# raw column -> clean English name
SP_RENAME = {
    "tx_tipo_lote": "lot_type",
    "dc_tipo_uso_imovel": "land_use",
    "qt_area_terreno": "lot_area_m2",
    "qt_area_construida": "built_area_m2",
    "nm_logradouro_completo": "street",
    "cd_numero_porta": "house_number",
}
SF_RENAME = {
    "zoning_code": "zoning_code",
    "street_name": "street",
    "from_address_num": "house_number",
}


# ---------- SP ----------
def sp_parcel_id(df):
    """Fiscal lot: setor+quadra+lote+digito (the SQL).
    Condo (lote 0000): setor+quadra + 'C' + condominio, e.g. 004016C02.
    Non-fiscal (V = access way, M = municipal): setor+quadra + type + lote.
    """
    base = df["cd_setor_fiscal"].str.zfill(3) + df["cd_quadra_fiscal"].str.zfill(3)
    sql = base + df["cd_lote"].str.zfill(4) + df["cd_digito_sql"].fillna("")
    condo = base + "C" + df["cd_condominio"].fillna("").str.zfill(2)
    other = base + df["cd_tipo_lote"] + df["cd_lote"].str.zfill(4)
    pid = sql.where(df["cd_lote"] != "0000", condo)
    return pid.where(df["cd_tipo_lote"] == "F", other)


def sp_classify(df):
    """Our GUESS of what each polygon is. A human must check it in QGIS."""
    guess = pd.Series("regular", index=df.index)
    guess[df["cd_lote"] == "0000"] = "condo"
    guess[df["cd_tipo_lote"] == "V"] = "access_way"
    guess[df["cd_tipo_lote"] == "M"] = "municipal"
    guess[df["tx_situ_lote"] == "INEXISTENTE"] = "inactive"
    return guess


def clean_sp(raw):
    """One polygon per lot already; build the key and classify."""
    raw["parcel_id"] = sp_parcel_id(raw)
    raw["qa_guess"] = sp_classify(raw)
    df = raw[["parcel_id", "qa_guess", *SP_RENAME, "geometry"]].rename(columns=SP_RENAME)
    return df, len(raw)  # expected rows: every raw polygon


# ---------- SF ----------
def clean_sf(raw):
    """Condo units are stacked copies of the lot: keep the parent record
    (blklot == mapblklot) of each physical lot and count its units."""
    raw["n_records"] = raw.groupby("mapblklot")["blklot"].transform("size")
    lots = raw[raw["blklot"] == raw["mapblklot"]].copy()
    expected = raw["mapblklot"].nunique()
    assert len(lots) == expected, f"{expected - len(lots)} lots have no parent record"

    lots["parcel_id"] = lots["mapblklot"].astype(str)
    lots["n_condo_units"] = lots["n_records"] - 1  # parent + units
    lots["qa_guess"] = np.where(lots["n_condo_units"] > 0, "condo", "regular")
    print(f"condo units: {lots['n_condo_units'].sum()}")

    df = lots[["parcel_id", "qa_guess", "n_condo_units", *SF_RENAME, "geometry"]]
    df = df.rename(columns=SF_RENAME)
    for col in ["land_use", "lot_area_m2", "built_area_m2"]:
        df[col] = np.nan  # SF: these come from the tax roll (next step)
    return df, expected


CLEANERS = {"sp": clean_sp, "sf": clean_sf}


# ---------- common ----------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=list(CLEANERS))
    region = parser.parse_args().region
    cfg = yaml.safe_load(Path(f"config/{region}.yml").read_text())

    raw = gpd.read_file(f"data/raw/{region}.gpkg", layer="raw_parcels")

    # 1-2. Region-specific: parcel ID, lot class, clean columns
    df, expected = CLEANERS[region](raw)
    dup = df["parcel_id"].duplicated(keep=False)
    if dup.any():
        print(df.loc[dup, ["parcel_id", "qa_guess"]].sort_values("parcel_id"))
    assert not dup.any(), f"{dup.sum()} parcels share a parcel_id"

    # 3. Geometry: fix invalid polygons instead of dropping them
    invalid = ~df.is_valid
    print(f"invalid geometries fixed: {invalid.sum()}")
    df.loc[invalid, "geometry"] = df.loc[invalid, "geometry"].make_valid()

    # 4. Areas: geometric area in meters (same method in both cities) + FAR
    df["area_geom_m2"] = df.geometry.to_crs(cfg["crs_measure"]).area.round(1)
    lot = df["lot_area_m2"].replace(0, np.nan)
    df["far"] = (df["built_area_m2"] / lot).round(2)

    # 5. Validation: expected number of lots
    assert len(df) == expected, f"got {len(df)} lots, expected {expected}"

    out = Path(f"data/staging/{region}.gpkg")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_file(out, layer="stg_parcels", driver="GPKG")
    print(f"{len(df)} lots -> {out}")
    print(df["qa_guess"].value_counts())
    print(f"total geometric area: {df['area_geom_m2'].sum() / 1e6:.2f} km2")

    # 6. QA layer: only special cases, with empty fields for human review
    qa_out = Path(f"data/qa/{region}_review.gpkg")
    if qa_out.exists():
        print(f"{qa_out} already exists, not overwritten (your review is safe)")
        return
    qa = df[df["qa_guess"] != "regular"].copy()
    qa["review"] = ""  # fill in QGIS: right / wrong / unsure
    qa["note"] = ""
    qa_out.parent.mkdir(parents=True, exist_ok=True)
    qa.to_file(qa_out, layer="qa_review", driver="GPKG")
    print(f"{len(qa)} cases to review -> {qa_out}")


if __name__ == "__main__":
    main()
