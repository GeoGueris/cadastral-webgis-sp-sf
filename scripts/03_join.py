"""Join fiscal records (SP IPTU, SF Assessor tax roll) to the clean parcels.

Adds land use, built area, assessed values and the actual FAR to every lot.

Usage: python scripts/03_join.py --region sf
       python scripts/03_join.py --region sp --iptu-zip ~/Downloads/IPTU_2026.zip

Output: data/staging/<region>.gpkg, layer stg_parcels_fiscal (+ meta row).
"""
import argparse
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import yaml

SQFT_TO_M2 = 0.09290304  # exact (international foot)
SODA_LIMIT = 200000

# Columns that identify people. They are never read from disk (LGPD / privacy).
PERSONAL = re.compile(r"NOME|CPF|CNPJ|CONTRIBUINTE [12]|TIPO DE CONTRIBUINTE", re.I)
# SF: exemption fields reveal whether the owner lives in the home -> dropped.
SF_DROP = ["homeowner_exemption_value", "exemption_code", "exemption_code_definition",
           "misc_exemption_value", "percent_of_ownership"]

# Common land-use groups, so both cities can share one legend.
# Keyword rules, checked in order; first match wins. Unmatched -> "other".
USE_RULES = [
    ("other", r"n[ãa]o resid"),  # SP GIS "Não residencial": must come before "resid"
    ("vacant", r"terreno|vacant"),
    ("mixed", r"misto|mixed|e outro uso|loja e resid"),
    ("residential", r"resid|apartament|apartment|dwelling|flat|condominium|"
                    r"cooperative|tic bldg|town ?house"),
    ("parking", r"garag|estaciona|parking"),
    ("industrial", r"ind[uú]str|warehouse|armaz|dep[oó]sito|pdr"),
    ("institutional", r"templo|escola|hospital|government|\bgov\b|institut|church|"
                      r"school|cultur|esport|club|lodge|police|fire station|library|"
                      r"theat|convalescent|nursing"),
    ("commercial", r"com[eé]rci|commercial|office|escrit|servi[cç]o|retail|hotel|"
                   r"motel|bank|gas station|loja|oficina|posto"),
]


def use_group(text):
    """Map a source land-use label to a common group (see USE_RULES)."""
    if not isinstance(text, str) or not text.strip():
        return None
    for group, pattern in USE_RULES:
        if re.search(pattern, text, re.I):
            return group
    return "other"


# ---------- SF ----------
def sf_download_roll(cfg, path):
    """Latest closed roll year for the Mission, saved as raw CSV (cached)."""
    if path.exists():
        print(f"using cached {path}")
        return pd.read_csv(path, dtype=str)
    portal, ds = cfg["sources"]["portal"], cfg["sources"]["tax_rolls"]
    hood = cfg["boundary"]["filter_value"]
    year = pd.read_json(f"{portal}/resource/{ds}.json?$select=max(closed_roll_year)%20as%20y")
    year = int(year["y"].iloc[0])
    query = urllib.parse.urlencode({
        "$where": f"analysis_neighborhood = '{hood}' AND closed_roll_year = '{year}'",
        "$limit": SODA_LIMIT})
    roll = pd.read_csv(f"{portal}/resource/{ds}.csv?{query}", dtype=str)
    assert len(roll) < SODA_LIMIT, "row limit reached: data may be truncated"
    path.parent.mkdir(parents=True, exist_ok=True)
    roll.to_csv(path, index=False)
    return roll


def join_sf(cfg, args):
    lots = gpd.read_file("data/staging/sf.gpkg", layer="stg_parcels")
    raw = gpd.read_file("data/raw/sf.gpkg", layer="raw_parcels", ignore_geometry=True)
    roll = sf_download_roll(cfg, Path("data/raw/fiscal/sf_taxroll_mission.csv"))
    roll = roll.drop(columns=[c for c in SF_DROP if c in roll], errors="ignore")
    year = roll["closed_roll_year"].iloc[0]

    # 1. Each roll row is a blklot (unit or lot). Find its physical lot (mapblklot).
    unit_to_lot = raw.drop_duplicates("blklot").set_index("blklot")["mapblklot"]
    roll["mapblklot"] = roll["parcel_number"].map(unit_to_lot)
    direct = roll["mapblklot"].isna() & roll["parcel_number"].isin(lots["parcel_id"])
    roll.loc[direct, "mapblklot"] = roll.loc[direct, "parcel_number"]
    orphans = roll["mapblklot"].isna()
    print(f"roll {year}: {len(roll)} rows | without parcel: {orphans.sum()}")
    roll = roll[~orphans]

    num = ["property_area", "lot_area", "number_of_units", "number_of_stories",
           "assessed_land_value", "assessed_improvement_value", "year_property_built"]
    roll[num] = roll[num].apply(pd.to_numeric, errors="coerce")

    # 2. Aggregate units to the lot. Sum property_area (each unit has its own floor
    # area); never sum lot_area (repeated or 0 on condo units).
    # Lot use = the use with the largest summed floor area (a 212-unit condo
    # with one big garage stays residential).
    by_use = (roll.groupby(["mapblklot", "use_definition", "property_class_code_definition"],
                           dropna=False)["property_area"].sum().reset_index()
              .sort_values("property_area", ascending=False).drop_duplicates("mapblklot")
              .set_index("mapblklot"))
    first = roll.drop_duplicates("mapblklot").set_index("mapblklot")
    agg = roll.groupby("mapblklot").agg(
        n_roll_records=("parcel_number", "size"),
        built_area_sqft=("property_area", "sum"),
        lot_area_roll_sqft=("lot_area", "max"),
        n_dwelling_units=("number_of_units", "sum"),
        n_stories=("number_of_stories", "max"),
        land_value_usd=("assessed_land_value", "sum"),
        improvement_value_usd=("assessed_improvement_value", "sum"),
    )
    agg["year_built"] = (roll[roll["year_property_built"] > 1800]
                         .groupby("mapblklot")["year_property_built"].min())
    agg["land_use"] = by_use["use_definition"]
    agg["land_use_detail"] = by_use["property_class_code_definition"]
    agg["zoning_roll"] = first["zoning_code"]

    # 3. Attach to lots (keep every lot, even without roll record)
    lots = lots.drop(columns=["land_use", "lot_area_m2", "built_area_m2", "far"])
    out = lots.merge(agg, left_on="parcel_id", right_index=True, how="left")
    out["built_area_m2"] = (out["built_area_sqft"] * SQFT_TO_M2).round(1)
    out["lot_area_m2"] = (out["lot_area_roll_sqft"] * SQFT_TO_M2).round(1)
    out.loc[out["lot_area_m2"] <= 0, "lot_area_m2"] = np.nan
    out["fiscal_year"] = year
    out = out.drop(columns=["built_area_sqft", "lot_area_roll_sqft"])

    # Built area 0 on a lot that has an assessed building = missing, not empty.
    # Left as 0 it would look like a fully unbuilt lot.
    missing = out["built_area_m2"].eq(0) & out["improvement_value_usd"].gt(0)
    out.loc[missing, "built_area_m2"] = np.nan
    out["n_stories"] = out["n_stories"].where(out["n_stories"] > 0)
    print(f"built area 0 but building assessed -> set to null: {missing.sum()}")

    # 4. Validation: lot area in the roll vs polygon area (independent sources)
    ratio = out["lot_area_m2"] / out["area_geom_m2"]
    ok = ratio.between(0.9, 1.1)
    print(f"roll lot area within 10% of polygon: {ok.sum()} of {ratio.notna().sum()} "
          f"({ok.sum() / ratio.notna().sum():.1%})")
    return out


# ---------- SP ----------
def sp_read_iptu(zip_path, prefixes, cache):
    """Read the citywide IPTU CSV in chunks, keep only Cambuci blocks and
    only non-personal columns. Cached as a small CSV."""
    if cache.exists():
        print(f"using cached {cache}")
        return pd.read_csv(cache, dtype=str)
    assert zip_path, "SP needs --iptu-zip (GeoSampa > Download > Cadastro > IPTU)"
    # IPTU_2026 is UTF-8 (older years were Latin-1): try UTF-8 first
    enc = "utf-8"
    try:
        pd.read_csv(zip_path, sep=";", encoding=enc, nrows=50_000, dtype=str)
    except UnicodeDecodeError:
        enc = "latin-1"
    print(f"IPTU encoding: {enc}")
    header = pd.read_csv(zip_path, sep=";", encoding=enc, nrows=0).columns
    keep = [c for c in header if not PERSONAL.search(c) or c == "NUMERO DO CONTRIBUINTE"]
    print(f"IPTU columns dropped (personal): {sorted(set(header) - set(keep))}")
    parts = []
    for chunk in pd.read_csv(zip_path, sep=";", encoding=enc, dtype=str,
                             usecols=keep, chunksize=200_000):
        sql = chunk["NUMERO DO CONTRIBUINTE"].str.replace(r"\D", "", regex=True)
        parts.append(chunk[sql.str[:6].isin(prefixes)])
    iptu = pd.concat(parts)
    cache.parent.mkdir(parents=True, exist_ok=True)
    iptu.to_csv(cache, index=False)
    return iptu


def br_number(s):
    """'1.234,5' -> 1234.5 and '4394.00' -> 4394.0. Older IPTU files use the
    Brazilian decimal comma; IPTU_2026 uses a decimal point."""
    s = s.astype(str).str.strip()
    s = s.where(~s.str.contains(","), s.str.replace(".", "", regex=False))
    return pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce")


def join_sp(cfg, args):
    lots = gpd.read_file("data/staging/sp.gpkg", layer="stg_parcels")
    raw = gpd.read_file("data/raw/sp.gpkg", layer="raw_parcels", ignore_geometry=True)
    prefixes = set(lots["parcel_id"].str[:6])
    zip_path = Path(args.iptu_zip).expanduser() if args.iptu_zip else None
    iptu = sp_read_iptu(zip_path, prefixes, Path("data/raw/fiscal/sp_iptu_cambuci.csv"))
    year = iptu["ANO DO EXERCICIO"].iloc[0] if "ANO DO EXERCICIO" in iptu else "unknown"

    iptu["sql"] = iptu["NUMERO DO CONTRIBUINTE"].str.replace(r"\D", "", regex=True)
    for col, name in [("AREA CONSTRUIDA", "built"), ("AREA DO TERRENO", "lot"),
                      ("VALOR DO M2 DO TERRENO", "land_m2_value")]:
        iptu[name] = br_number(iptu[col])

    # 1. Each IPTU row is a taxable unit. Find its GIS polygon:
    #    regular lot -> same SQL; condo unit -> setor+quadra+'C'+condominio.
    regular = set(lots.loc[lots["qa_guess"] != "condo", "parcel_id"])
    iptu["parcel_id"] = iptu["sql"].where(iptu["sql"].isin(regular))
    condo_col = next((c for c in iptu if "CONDOMINIO" in c.upper()), None)
    if condo_col:
        code = iptu[condo_col].str.replace(r"\D", "", regex=True).str[:2].str.zfill(2)
        condo_id = iptu["sql"].str[:6] + "C" + code
        is_condo = iptu["parcel_id"].isna() & (code != "00")
        iptu.loc[is_condo, "parcel_id"] = condo_id[is_condo]
    else:
        print("WARNING: no condominium column in IPTU; condo units stay unmatched")
    unmatched = iptu["parcel_id"].isna() | ~iptu["parcel_id"].isin(lots["parcel_id"])
    print(f"IPTU {year}: {len(iptu)} units | without polygon: {unmatched.sum()}")
    iptu = iptu[~unmatched]

    # 2. Aggregate units to the polygon. Built area is summed; lot area is the
    #    whole condo lot repeated on every unit, so take the max.
    biggest = iptu.sort_values("built", ascending=False).drop_duplicates("parcel_id")
    g = iptu.groupby("parcel_id")
    agg = pd.DataFrame({
        "n_iptu_units": g.size(),
        "built_area_iptu_m2": g["built"].sum(),
        "lot_area_iptu_m2": g["lot"].max(),
        "land_value_m2_brl": g["land_m2_value"].max(),
    })
    # Polygon use = IPTU use with the largest summed built area (same rule as SF)
    use = (iptu.groupby(["parcel_id", "TIPO DE USO DO IMOVEL"])["built"].sum()
           .reset_index().sort_values("built", ascending=False)
           .drop_duplicates("parcel_id").set_index("parcel_id"))
    agg["land_use_detail"] = use["TIPO DE USO DO IMOVEL"]
    for src, dst in [("TIPO DE PADRAO DA CONSTRUCAO", "building_standard"),
                     ("QUANTIDADE DE PAVIMENTOS", "n_stories")]:
        if src in biggest:
            agg[dst] = biggest.set_index("parcel_id")[src]
    agg["n_stories"] = pd.to_numeric(agg.get("n_stories"), errors="coerce")
    if "ANO DA CONSTRUCAO CORRIGIDO" in iptu:
        years = pd.to_numeric(iptu["ANO DA CONSTRUCAO CORRIGIDO"], errors="coerce")
        agg["year_built"] = years[years > 1800].groupby(iptu["parcel_id"]).min()

    out = lots.drop(columns=["far"]).merge(agg, left_on="parcel_id",
                                           right_index=True, how="left")
    # 3. Validation: regular lots, GIS built area (lote_cidadao) vs IPTU sum.
    reg = out["qa_guess"].eq("regular") & out["built_area_m2"].gt(0)
    diff = (out.loc[reg, "built_area_iptu_m2"] / out.loc[reg, "built_area_m2"] - 1).abs()
    print(f"regular lots: IPTU built area within 1% of GIS: {(diff < 0.01).sum()} "
          f"of {reg.sum()}")
    ratio = out["lot_area_iptu_m2"] / out["area_geom_m2"]
    ok = ratio.between(0.9, 1.1)
    print(f"IPTU lot area within 10% of polygon: {ok.sum()} of {ratio.notna().sum()}")

    # IPTU wins where it exists (it sums condo units); GIS keeps the rest.
    out["built_area_m2"] = out["built_area_iptu_m2"].fillna(out["built_area_m2"]).round(1)
    out["lot_area_m2"] = out["lot_area_m2"].fillna(out["lot_area_iptu_m2"]).round(1)
    out["land_use"] = out["land_use"].fillna(out["land_use_detail"])
    out["fiscal_year"] = year

    # Lots still without lot area: explain why (pending item from 02_clean)
    miss = out["lot_area_m2"].isna()
    print("lots without lot area, by class:")
    print(out.loc[miss, "qa_guess"].value_counts().to_string())
    return out.drop(columns=["built_area_iptu_m2"])


JOINERS = {"sp": join_sp, "sf": join_sf}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=list(JOINERS))
    parser.add_argument("--iptu-zip", help="SP only: path to the GeoSampa IPTU zip")
    args = parser.parse_args()
    cfg = yaml.safe_load(Path(f"config/{args.region}.yml").read_text())

    df = JOINERS[args.region](cfg, args)

    # Actual FAR, same denominator in both cities: polygon area in metric CRS.
    df["far"] = (df["built_area_m2"] / df["area_geom_m2"]).round(2)
    # The detailed class ("Vacant Lot Residential") beats the generic use
    # ("Miscellaneous/Mixed-Use") when the source has one.
    label = df["land_use_detail"] if "land_use_detail" in df else df["land_use"]
    group = label.map(use_group)
    fallback = group.isna() | group.eq("other")
    df["use_group"] = group.where(~fallback, df["land_use"].map(use_group))

    # Validation: FAR cannot exceed the number of stories by much
    # (that would mean more than 100% lot coverage on every floor).
    if "n_stories" in df:
        bad = df["far"] > df["n_stories"] * 1.2  # NaN stories -> not flagged
        print(f"FAR above stories x1.2 (check in QA): {bad.sum()} "
              f"(condos: {(bad & df['qa_guess'].eq('condo')).sum()})")
        df["qa_far_flag"] = bad
    print(df["far"].describe(percentiles=[.25, .5, .75, .95]).round(2).to_string())
    print(df["use_group"].value_counts(dropna=False).to_string())
    unmapped = df.loc[df["use_group"] == "other", "land_use"].value_counts()
    if len(unmapped):
        print("land uses mapped to 'other':", unmapped.head(10).to_dict())

    out = Path(f"data/staging/{args.region}.gpkg")
    df.to_file(out, layer="stg_parcels_fiscal", driver="GPKG")
    meta = pd.DataFrame([{
        "dataset_id": f"{args.region}_fiscal",
        "source": "SF Assessor tax roll (DataSF wv5m-vpq2)" if args.region == "sf"
                  else "SP IPTU cadastro fiscal (GeoSampa)",
        "reference_date": str(df["fiscal_year"].iloc[0]),
        "download_date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_features": len(df),
        "lineage": "scripts/03_join.py",
    }])
    pyogrio.write_dataframe(meta, out, layer="meta_fiscal")
    print(f"{len(df)} lots, {df['built_area_m2'].notna().sum()} with built area -> {out}")


if __name__ == "__main__":
    main()
