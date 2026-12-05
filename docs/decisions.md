# Decision log

## 2026-12-05 · Study areas: Cambuci (SP) x Mission (SF)
- **Context:** need comparable areas in size and land-use profile.
- **Options:** Cambuci x Mission; Santa Cecilia x SoMa; Mooca x Bayview.
- **Decision:** Cambuci x Mission.
- **Reason:** 7,094 vs 7,292 physical lots (3% diff), 3.9 vs 4.9 km2, both mixed-use central areas with industrial heritage (GeoSampa WFS and DataSF, queried 2026-12-05).
- **Consequence:** compare lot to lot (SP lote fiscal x SF mapblklot), not units. Santa Cecilia x SoMa kept as a condo-topic section in br-vs-us.md.

## 2026-12-05 · Store data in the source CRS
- **Context:** convencoes.md said store in EPSG:4674 (BR).
- **Decision:** store raw/staging in the CRS delivered by the source; reproject only to measure, combine layers or publish.
- **Reason:** every reprojection is a transformation that can add error (e.g. WGS84 to NAD83, 1-2 m in the US) and hides lineage.
- **Consequence:** SP stored 31983, SF 4326 (to confirm on download); measure in 31983 and 2227.

## 2026-12-05 · One GeoPackage per region
- **Options:** single file for both cities; one per region.
- **Decision:** sp.gpkg and sf.gpkg, layers prefixed raw_, staging_, publish_, plus meta_datasets.
- **Reason:** keeps CRS, licenses and validation separate; GeoPackage has no schemas.

## 2026-12-05 · Development environment: WSL2 (Ubuntu)
- **Context:** Windows Smart App Control blocked unsigned conda-forge DLLs (zlib.dll, 0xc0e90002).
- **Options:** disable Smart App Control; pip wheels; Codespaces; WSL2.
- **Decision:** WSL2 Ubuntu 26.04 with Miniforge.
- **Reason:** keeps OS protection, native geospatial stack, matches servers.

## 2026-12-05 · Application ideas: start with territorial planning
- **Context:** the case should connect the technical map to planning theory.
- **Options:** citizen access; underused lots + environment; open data for journalists; tax fairness (dropped).
- **Decision:** core map first, then applications one at a time, starting with "Where could the city grow and doesn't?": lots with actual FAR far below allowed, crossed with zoning, permeability and PEUC notices.
- **Theory (to verify before citing):** Neil Smith (rent gap, 1979); Estatuto da Cidade (social function of property, PEUC, progressive IPTU); SP Plano Diretor (transit axes, Quota Ambiental); SF Eastern Neighborhoods Plan.
- **Limit:** viewer of public data; no property valuation (requires licensed professional).

## 2026-12-05 · SF measurement CRS: UTM 10N instead of State Plane
- **Context:** areas must be compared with SP (UTM 23S, meters).
- **Options:** EPSG:2227 (CA State Plane zone 3, US feet; local standard) or EPSG:32610 (UTM 10N, meters).
- **Decision:** EPSG:32610. Same projection family and unit as SP, no ft²→m² conversion.
- **Trade-off:** State Plane is the local standard; documented in br-vs-us.md instead of used in calculations.
