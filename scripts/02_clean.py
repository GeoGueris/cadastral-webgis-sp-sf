"""Clean raw SP parcels into a staging layer + a QA review layer.

Usage: python scripts/02_clean.py --region sp
"""
import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

# raw column -> clean English name (same names will be used for SF)
RENAME = {
    "tx_tipo_lote": "lot_type",
    "dc_tipo_uso_imovel": "land_use",
    "qt_area_terreno": "lot_area_m2",
    "qt_area_construida": "built_area_m2",
    "nm_logradouro_completo": "street",
    "cd_numero_porta": "house_number",
}


def build_parcel_id(df):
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


def classify(df):
    """Our GUESS of what each polygon is. A human must check it in QGIS."""
    guess = pd.Series("regular", index=df.index)
    guess[df["cd_lote"] == "0000"] = "condo"
    guess[df["cd_tipo_lote"] == "V"] = "access_way"
    guess[df["cd_tipo_lote"] == "M"] = "municipal"
    guess[df["tx_situ_lote"] == "INEXISTENTE"] = "inactive"
    return guess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=["sp"])
    region = parser.parse_args().region

    raw = gpd.read_file(f"data/raw/{region}.gpkg", layer="raw_parcels")
    n_raw = len(raw)

    # 1. Parcel ID (text, never number) + our guess of the polygon type
    raw["parcel_id"] = build_parcel_id(raw)
    raw["qa_guess"] = classify(raw)
    dup = raw["parcel_id"].duplicated(keep=False)
    if dup.any():
        print(raw.loc[dup, ["parcel_id", "qa_guess"]].sort_values("parcel_id"))
    assert not dup.any(), f"{dup.sum()} parcels share a parcel_id"

    # 2. Keep only the columns we need, with clean names
    df = raw[["parcel_id", "qa_guess", *RENAME, "geometry"]].rename(columns=RENAME)

    # 3. Geometry: fix invalid polygons instead of dropping them
    invalid = ~df.is_valid
    print(f"invalid geometries fixed: {invalid.sum()}")
    df.loc[invalid, "geometry"] = df.loc[invalid, "geometry"].make_valid()

    # 4. FAR (CA): missing or zero lot area -> NaN, never a fake number
    lot = df["lot_area_m2"].replace(0, np.nan)
    df["far"] = (df["built_area_m2"] / lot).round(2)

    # 5. Validation: no parcel lost
    assert len(df) == n_raw, "row count changed during cleaning"

    out = Path(f"data/staging/{region}.gpkg")
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_file(out, layer="stg_parcels", driver="GPKG")
    print(f"{len(df)} parcels -> {out}")
    print(df["qa_guess"].value_counts())
    print(df["far"].describe())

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
