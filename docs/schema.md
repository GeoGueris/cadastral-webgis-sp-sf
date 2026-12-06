# Database schema

Format: **GeoPackage**, one file per region (`data/processed/sp.gpkg`, `data/processed/sf.gpkg`).

Why not PostGIS: the web map is static (PMTiles on GitHub Pages), so no live
database server is needed. A GeoPackage is one file, opens in QGIS, and keeps
the project reproducible on any machine. PostGIS stays the upgrade path if the
platform ever needs live queries (`sql/` is kept for that).

GeoPackage has no schemas, so the convention's schemas become **name prefixes**:
`meta_`, `analysis_`, `publish_`. Raw and staging layers stay in
`data/raw/` and `data/staging/` (rebuilt by scripts 01 to 05).

## meta_datasets (no geometry, one row per source layer)

| column | type | example |
|---|---|---|
| dataset_id (PK) | text | `sp_parcels`, `sf_tax_roll` |
| title | text | Lotes (lote_cidadao) |
| source | text | GeoSampa / DataSF |
| url | text | exact service or dataset URL |
| license | text | as stated by the source |
| reference_date | text | date of the data, not of the download |
| download_date | text | ISO 8601 |
| crs_original / crs_stored | text / int | `none declared` / 31983 |
| scale_or_resolution | text | cadastral, not stated by source |
| quality_level | text | N3 |
| quality_report | text | short result of the validation |
| lineage | text | scripts that produced it |

## analysis_parcels (polygon, one row per physical lot)

Stored in the source CRS (SP 31983, SF 4326), as decided on 2026-12-05.
Areas were measured in each city's metric CRS (31983 / 32610).

| column | type | note |
|---|---|---|
| parcel_id (PK) | text | SP: SQL or condo key; SF: mapblklot |
| qa_guess | text | regular, condo, access_way, municipal, inactive |
| n_units | int | SP: IPTU units; SF: roll records |
| land_use | text | source label (kept as published) |
| use_group | text | common legend for both cities |
| lot_area_m2 | real | cadastral area (reference only) |
| area_geom_m2 | real | polygon area, FAR denominator |
| built_area_m2 | real | IPTU sum / roll sum (sq ft → m²) |
| n_stories | int | null when unknown |
| year_built | int | |
| far | real | built_area_m2 / area_geom_m2 |
| zone_code | text | SP zone or SF district |
| height_district | text | SF only |
| ouc_perimeter | text | SP only: Adesão / Expandido |
| far_basic | real | SP CA básico; SF same as far_max |
| far_max | real | permitted FAR used by the indicator |
| far_max_source | text | which rule gave far_max |
| residential_exempt | bool | SF Sec. 124(b): cap does not bind housing |
| far_review | bool | SP cases the simple rule cannot settle |
| far_ratio | real | far / far_max |
| far_class | text | indicator class or reason for no class |
| fiscal_year | text | IPTU year / roll year |
| land_value_* / improvement_value_usd | real | kept for analysis, **not published** |
| geom | polygon | spatial index |

## publish_parcels (polygon, EPSG:4326, both cities in one layer for the web)

Subset of `analysis_parcels` plus `region`. **No addresses, no assessed values,
no unit-level data.** Geometry simplified only in the tiles, never here.

## How to read the files

`scripts/06_database.py` builds both files and the combined
`data/outputs/parcels_web.fgb`, the input of `scripts/07_tiles.py`.
