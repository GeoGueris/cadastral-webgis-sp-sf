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
        df.loc[exempt & df["use_group"].eq("residential"), "far_class"] = "housing not FAR-capped"
    if "far_review" in df:
        df.loc[df["far_review"].fillna(False).astype(bool), "far_class"] = "needs review"

    # Validation: lots far above the limit are rare in a real city; many of
    # them would point to a wrong table value or a wrong join.
    above = df["far_class"].eq("above limit (>100%)")
    print(f"above permitted FAR: {above.sum()} of {df['far_ratio'].notna().sum()}")
    print(df["far_class"].value_counts().to_string())
    print(df.groupby("use_group")["far_ratio"].median().round(2).to_string())

    df.to_file(path, layer="stg_parcels_indicator", driver="GPKG")
    print(f"-> {path} (stg_parcels_indicator)")


if __name__ == "__main__":
    main()
