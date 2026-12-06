"""Simple indicator: how much of the permitted FAR each lot already uses.

    far_ratio = actual FAR / permitted FAR (far_max)

This is a descriptive indicator only. It is NOT the "where could the city
grow" methodology (that needs official/scientific methods, environmental
and social factors, and is a separate study).

Usage: python scripts/05_indicator.py --region sp
Output: data/staging/<region>.gpkg, layer stg_parcels_indicator.
"""
import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

# Class limits (share of the permitted FAR already built). Round numbers,
# chosen for reading, not taken from a norm. Dropped: quantile classes, which
# would change between cities and hide that one city is denser overall.
BINS = [0, 0.25, 0.75, 1.0, np.inf]
LABELS = ["low (<25%)", "partial (25-75%)", "near limit (75-100%)", "above limit (>100%)"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True, choices=["sp", "sf"])
    region = parser.parse_args().region
    path = Path(f"data/staging/{region}.gpkg")
    df = gpd.read_file(path, layer="stg_parcels_zoning")

    df["far_ratio"] = (df["far"] / df["far_max"]).round(2)
    df["far_class"] = pd.cut(df["far_ratio"], BINS, labels=LABELS,
                             include_lowest=True).astype(str)
    # Why a lot has no class, so the map can say it instead of showing a gap
    df.loc[df["far_max"].isna(), "far_class"] = "no permitted FAR"
    df.loc[df["far"].isna(), "far_class"] = "no built area data"
    # SF Sec. 124(b): the FAR cap does not apply to housing in R, NC and
    # mixed-use districts. A residential lot there is neither "above" nor
    # "below" the cap; its envelope is set by height and bulk instead.
    if "residential_exempt" in df:
        exempt = df["residential_exempt"].fillna(False).astype(bool)
        housing = exempt & df["use_group"].eq("residential")
        df.loc[housing, "far_class"] = "housing not FAR-capped"
        df.loc[housing, "far_ratio"] = np.nan  # a ratio to a cap that does not apply
    if "far_review" in df:
        df.loc[df["far_review"].fillna(False).astype(bool), "far_class"] = "needs review"
        # ZOE (e.g. the 14 ha army base on Rua da Independencia): the limit is
        # set case by case, so it is a known special case, not an open question
        df.loc[df["zone_code"].eq("ZOE"), "far_class"] = "special zone (case by case)"

    # Public squares, traffic islands, access ways: "how much of the permitted
    # FAR is used" does not apply. Private lots the OUC marks as future parks
    # get their own class (planned change of use, not unused potential).
    block = df.get("ouc_block_type", pd.Series(index=df.index, dtype=object))
    public = (df["qa_guess"].isin(["municipal", "access_way"])
              | df["zone_code"].eq("Praça/Canteiro")
              | block.isin(["Parques, praças e canteiros existentes",
                            "Área verde a requalificar"]))
    df.loc[public, ["far_ratio"]] = np.nan
    df.loc[public, "far_class"] = "public space (not applicable)"
    # At least half the lot inside the planned park (some lots touch it by 1%).
    # ZEIS-3 lots included: the class reports the OUC map, not which rule wins.
    share = df.get("ouc_share", pd.Series(0, index=df.index)).fillna(0)
    # The plan is a separate fact from what exists today: the lot keeps its
    # FAR class (72 of 97 are built) and the map draws the plan as an outline.
    df["planned_park"] = block.eq("Área Verde proposta") & share.ge(0.5) & ~public
    print(f"lots in a planned OUC park (>=50% of area): {df['planned_park'].sum()}")

    # Validation: lots far above the limit are rare in a real city; many of
    # them would point to a wrong table value or a wrong join.
    above = df["far_class"].eq("above limit (>100%)")
    valid = df["far_class"].isin(LABELS)
    print(f"indicator valid for {valid.sum()} of {len(df)} lots; "
          f"above permitted FAR: {above.sum()} of {valid.sum()}")
    odd = df["use_group"].eq("vacant") & df["far_ratio"].ge(0.25)
    print(f"'vacant' lots using >=25% of permitted FAR (check use label): {odd.sum()}")
    print(df["far_class"].value_counts().to_string())
    print(df[valid].groupby("use_group")["far_ratio"].median().round(2).to_string())

    df.to_file(path, layer="stg_parcels_indicator", driver="GPKG")
    print(f"-> {path} (stg_parcels_indicator)")


if __name__ == "__main__":
    main()
