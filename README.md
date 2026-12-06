# Cadastral WebGIS: São Paulo vs San Francisco

A reproducible pipeline and static web map comparing the urban cadastre of
**Cambuci (São Paulo, Brazil)** and the **Mission (San Francisco, USA)**: lots,
fiscal records, zoning, and how much of the permitted floor area each lot
already uses.

Student portfolio project (Geography undergraduate). Descriptive use of public
data only: not a legal opinion on zoning and not a property valuation.

## What it shows

| | Cambuci, SP | Mission, SF |
|---|---|---|
| Lot polygons | 7,097 | 7,292 physical lots (12,169 records) |
| Fiscal source | IPTU 2026 (27,364 units) | Assessor roll 2025 (11,154 rows) |
| Zoning | Lei 18.081/2024 + OUC Bairros do Tamanduateí | Zoning + Height and Bulk districts |
| Permitted FAR | CA máximo (zone or OUC block) | Planning Code Table 124 / 210.3 |

The map has two themes: **land use** (one legend for both cities) and **FAR used
vs permitted** (`far / far_max`). In most Mission districts the FAR cap does not
apply to housing (Planning Code Sec. 124(b)); those lots are shown as "housing
not FAR-capped" instead of being forced into a ratio.

See [docs/br-vs-us.md](docs/br-vs-us.md) for what the two cadastres model
differently, and [docs/decisions.md](docs/decisions.md) for every method choice
and the alternative that was dropped.

## Pipeline

| Script | Does |
|---|---|
| `01_download.py` | district boundary + lots (GeoSampa WFS, DataSF API) |
| `02_clean.py` | parcel keys, condo handling, valid geometry, metric area |
| `03_join.py` | fiscal records → land use, built area, actual FAR |
| `04_zoning.py` | zoning by largest overlap → permitted FAR |
| `05_indicator.py` | actual vs permitted FAR classes |
| `06_database.py` | final GeoPackages + web layer (schema: [docs/schema.md](docs/schema.md)) |
| `07_tiles.py` | PMTiles for the map in `web/` |

```bash
conda env create -f environment.yml && conda activate cadastral-webgis
for r in sp sf; do python scripts/01_download.py --region $r; python scripts/02_clean.py --region $r; done
python scripts/03_join.py --region sf
python scripts/03_join.py --region sp --iptu-zip ~/Downloads/IPTU_2026.zip   # manual download, see below
for r in sp sf; do python scripts/04_zoning.py --region $r; python scripts/05_indicator.py --region $r; done
python scripts/06_database.py && python scripts/07_tiles.py
# serve web/ with a server that supports HTTP Range requests (needed by PMTiles)
```

The SP IPTU file must be downloaded by hand (the portal blocks automated
clients): GeoSampa → Camadas → 5.05.1 Cadastro Fiscal → Lote → "Saiba mais" → IPTU.

## Data and CRS

| Dataset | Source | CRS stored / measured | License |
|---|---|---|---|
| SP lots, zoning, OUC | GeoSampa WFS | EPSG:31983 / 31983 | CC BY-SA (SMUL-PMSP-PRODAM) |
| SP IPTU 2026 | GeoSampa download | table | CC BY-SA |
| SF parcels, zoning, height | DataSF | EPSG:4326 / 32610 | ODC PDDL |
| SF tax roll 2025 | DataSF `wv5m-vpq2` | table | ODC PDDL |

Every layer's source, dates, CRS, scale and validation are stored in the
`meta_datasets` table of each GeoPackage. Raw data is never committed; the
scripts rebuild it. Published tiles derive from CC BY-SA data and are shared
under the same license.

## Validation (level N3, consistency)

- SP: IPTU built area equals GIS built area (±1%) in 6,463 of 6,496 regular lots.
- SF: roll lot area within 10% of the polygon in 96.9% of lots; zoning layer agrees with the parcel layer's zoning in 99.8%.
- Tiles hold every lot (14,389 of 14,389).
- Limits: SP IPTU lot area matches the polygon (±10%) in only 72% of lots; OUC exceptions (avenue strips, station areas) and ZOE are flagged, not modelled; "above limit" does not mean irregular construction.

## Privacy

IPTU columns that identify people are never loaded; SF exemption fields (which
reveal owner-occupancy) are dropped. The web layer has no addresses and no
assessed values, and `06_database.py` fails if such a column reaches it.

## Credits

Data: Prefeitura de São Paulo (GeoSampa, SMUL/PRODAM), City and County of San
Francisco (DataSF, Assessor-Recorder, Planning). Software: GeoPandas, GDAL,
PROJ, tippecanoe, PMTiles, MapLibre GL JS; basemap © OpenFreeMap, © OpenStreetMap
contributors. Code written with AI assistance (Claude); method choices,
validation and interpretation reviewed by the author.
