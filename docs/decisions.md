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

## 2026-12-05 · Parcel cleaning rules (02_clean)
- **SP duplicates:** 393 lots had no SQL check digit. Condos (lote 0000) get key setor+quadra+'C'+cd_condominio; non-fiscal lots get setor+quadra+type+lote (V = access way, M = municipal). All polygons kept; class stored in `qa_guess`. Dropped option: deleting them (would remove public areas and dense lots).
- **SF condos:** units are stacked identical copies of the lot (979 lots, 4,877 units). Keep the parent record (blklot == mapblklot), store `n_condo_units`. Dropped option: dissolve (unnecessary, geometries are identical).
- **Comparable area:** `area_geom_m2` computed in each city's metric CRS (31983 / 32610); cadastral areas kept separately.
- **Validation:** SP 7,097 lots; SF 12,169 records = 7,292 lots; lots cover ~78% (Cambuci) and ~67% (Mission) of the district area.
- **Pending:** SF FAR needs the tax roll; 41 SP lots without lot area; QA review deferred.

## 2026-12-06 · DataSF portal moved (config fix)
- **Context:** `data.sfgov.org` now answers HTTP 301 to `data.sf.gov`.
- **Decision:** point `config/sf.yml` to the new host.
- **Dropped:** relying on the redirect (clients that do not follow redirects fail silently or with HTML).

## 2026-12-06 · Fiscal join (03_join)
- **Sources:** SF Assessor Historical Secured Property Tax Rolls (DataSF `wv5m-vpq2`, closed roll 2025, 11,154 rows in the Mission). SP IPTU cadastro fiscal (GeoSampa bulk CSV, manual download: the site has an anti-bot check).
- **SF units → lot:** each roll row is a `blklot`; mapped to its `mapblklot` through the raw parcels. `property_area` is summed; `lot_area` is never summed (3,480 of 3,908 condo-unit rows have 0, others repeat the lot). 11 rows have no parcel; 57 of 7,292 lots have no roll record (45 condos, 12 regular).
- **SP units → polygon:** regular lots join on the SQL; condo units join on setor+quadra+'C'+condominium. Built area is summed; lot area (repeated on every unit) takes the max. All 297 SP condo polygons had no built area in the GIS layer, so the IPTU sum is the only source.
- **Privacy:** IPTU columns with names, CPF/CNPJ are never read (`usecols`). SF exemption fields (they reveal owner-occupancy) are dropped.
- **FAR denominator:** `area_geom_m2` in both cities. **Dropped:** cadastral lot area. It matches the polygon within 10% in 96.9% of SF lots, but has gross errors (max 58 million sq ft) and is 0 on most condo units.
- **Land use:** the SF detailed class is read before the generic one ("Vacant Lot Residential" was landing in "mixed"); the lot use is the one with the largest summed floor area (a 212-unit condo with a large garage stays residential). Common groups: residential, mixed, commercial, industrial, parking, institutional, vacant.
- **Missing vs zero:** SF built area 0 on a lot with an assessed improvement value is set to null. **Dropped:** keeping 0, which would make built lots look empty and inflate "room to grow".
- **Validation (N3, consistency):** roll lot area vs polygon (96.9% within 10%); FAR above 1.2 × stories flagged in `qa_far_flag` (stories 0 = unknown, not flagged).

## 2026-12-06 · Zoning and permitted FAR (04_zoning)
- **Join method:** largest overlap (lot area inside each zone). **Dropped:** representative point, which picks an arbitrary zone for lots split by a border (SF: 9 split by zoning, 116 by height district).
- **SF permitted FAR:** Planning Code Table 124 (Table 210.3 for PDR). Mixed-use and PDR districts take the value of their height district (40-48 ft 3.0; 50-58 ft 4.0; 65-68 ft 5.0; 80-85 ft 6.0; above 85 ft 7.5; SALI max 6.0). Base height = first number of the code (`85//120-R-4` → 85). District P has no FAR (92 lots).
- **SF residential exemption:** Sec. 124(b): "In R, RC, NC, and Mixed Use Districts, Floor Area Ratio limits shall not apply to Residential Uses". Stored per district (`residential_exempt`); the indicator does not classify residential lots there (832 of 878 lots "above the cap" were housing in exempt districts).
- **SP permitted FAR:** zone CA from Quadro 3 (Lei 16.402/2016 as amended by Lei 18.081/2024): ZM 1/2, ZC 1/2, ZEIS-3 1/4 (2 if lot < 500 m², note g). The whole Cambuci is inside the OUC Bairros do Tamanduateí (Lei 18.079/2024): in the Adesão perimeter the block CA max (T2c = 4, Q2/Q2a = 2) overrides the zone, except ZEIS (art. 13). Expandido follows the zone (art. 2 § 2 gives it no CA of its own; our reading, not express text).
- **Not modelled (flagged `far_review`):** Adesão lots with no block CA (parks, green areas), ZOE, the art. 11 avenue strips and the art. 21 station surroundings. **Dropped:** guessing those values.
- **SP zone field:** `cd_zoneamento_perimetro` (short code). `tx_zoneamento_perimetro` holds the long name and matched nothing in the table.
- **Validation (N3):** SF zoning layer vs zoning code on the parcel layer and on the tax roll, after removing hyphens ("RH2" = "RH-2"). The roll records zoning "as of last sale", so it lags.
- **Limit:** a study estimate from public data, not a legal opinion on what can be built.

## 2026-12-06 · Indicator: actual vs permitted FAR (05_indicator)
- **Formula:** `far_ratio = far / far_max`. Fixed classes: <25%, 25-75%, 75-100%, >100%, plus explicit reasons (no permitted FAR, no built area data, needs review, housing not FAR-capped).
- **Dropped:** quantile classes (change between cities and hide that one city is denser), and any "where to grow" score (deferred to a separate study with official/scientific methods and environmental and social factors).

## 2026-12-06 · Final database, tiles and web map (06, 07, web/)
- **Database:** GeoPackage per region (`meta_datasets`, `analysis_parcels`, `publish_parcels`), schema in `docs/schema.md`. **Dropped:** PostGIS, since a static map needs no live server; it stays the upgrade path.
- **Publishing:** one combined layer in EPSG:4326, without addresses or assessed values (the script fails if such a column reaches it) → FlatGeobuf → PMTiles (tippecanoe, z11-z16, no feature dropping; tile feature count must equal input lots).
- **Map:** MapLibre GL JS 5.24.1 (v6 has no UMD build) + pmtiles 4.4.1, pinned; OpenFreeMap Positron basemap (no API key); Okabe-Ito colors for land use (color-vision safe); GitHub Pages via Actions publishing `web/`. **Dropped:** a tile server or Mapbox (needs a key and hosting).

## 2026-12-06 · br-vs-us.md
- **Decision:** compare what each cadastre models (land vs taxable property), coverage, CRS and units, how buildable area is regulated, tax base, access and privacy.
- **Dropped:** a single ranking of "which city is denser": the units, denominators and legal meaning of FAR differ too much for one number.

## 2026-12-06 · SP fiscal join results and fixes
- **IPTU 2026:** UTF-8, decimal point, no taxpayer name or CPF/CNPJ columns (older years had them). Street name column is not read (not needed).
- **Join:** 27,364 units; 779 without polygon (468 belong to 16 condos missing from the lot layer). 295 of 297 condo polygons found. Regular lots: IPTU built area = GIS built area (±1%) in 6,463 of 6,496: the join is right.
- **Land use fix:** the GIS label "Não residencial" contains "resid" and was landing in residential (2,031 lots). Now the polygon use is the IPTU use with the largest summed built area (same rule as SF), and "não resid" is tested before "resid". **Dropped:** the GIS label, which is generic and says "Condomínio" for every condo.
- **Lot area limit:** IPTU lot area matches the polygon (±10%) in only 72% of SP lots (97% in SF), with median ratio 1.00: no scale error, but FAR depends on the polygon, so this is a documented limitation.
- **"Above limit" ≠ irregular:** 464 SP lots exceed the permitted FAR. Buildings may predate current law and IPTU built area includes areas the CA excludes (garages, etc.). Stated on the map.

## 2026-12-06 · Map review: the largest lot
- **Finding:** the biggest Cambuci lot (`03510301358`, 143,643 m², Rua da Independência) is in a ZOE and is almost certainly the Forte Cambuci army base (matched by street, zone and FAR 0.47 vs 0.52 cited in a 2024 CTLU document). Not a data error.
- **Decision:** ZOE lots get their own class, "special zone (case by case)", in grey; "needs review" uses a light orange. **Dropped:** a strong orange, which made one lot out of 7,097 dominate the map (large areas draw the eye regardless of how many lots they represent).

## 2026-12-06 · Map review: squares, traffic islands and split lots
- **Finding:** the orange shapes at Praça Alberto Lion are public squares and traffic islands (municipal lots, zone "Praça/Canteiro", OUC "parks, squares and islands"). One irregular lot next to them (Av. do Estado, workshop, CA 1.05 of 2) was flagged by mistake.
- **Cause of the mistake:** the overlap join picked the single largest OUC polygon (42%), below the 50% threshold, although three polygons with the same CA 2 covered 75%.
- **Fix:** overlap areas are summed per attribute value before picking the largest. **Dropped:** lowering the threshold, which would hide genuinely split lots.
- **New classes:** "public space (not applicable)" for municipal lots, access ways, squares and green areas to requalify (a ratio of built area makes no sense there); "planned park (OUC), not built yet" for private lots the OUC plans to turn into parks (a planned change of use, not unused potential).
- **Proposed green area threshold:** only lots with at least 50% of their area inside the planned park (28 of 125 touched it by less, some by 1%). ZEIS-3 lots stay in the class: it reports what the OUC map says; which rule prevails is a legal question left open.

## 2026-12-06 · Human review by stratified sample (08, 09)
- **Trigger:** a "proposed green area" block is warehouses on satellite imagery. The data is right (the OUC plans a park there), but the class name misled. Renamed "planned park (OUC), not built yet".
- **Decision:** measure thematic accuracy on a stratified random sample: up to 25 lots per map class and city (fixed seed), classes smaller than that reviewed in full. Reviewer marks class and land use right / wrong / unsure over satellite imagery; 09 reports the share right with a 95% Wilson interval per class (ISO 19157 / ET-CQDG thematic accuracy).
- **Dropped:** reviewing every lot (weeks) and reviewing only odd-looking lots (biased: finds errors only where we already looked).
- **Revised:** planned parks are no longer a fill class. The lot keeps its FAR class (72 of 97 are built today) and the plan is drawn as a dashed green outline. **Dropped:** a green fill, which made a plan look like an existing park. Reality and plan are different layers of information.

## 2026-12-07 · Overlays: plans, rules and hazards (06b_overlays)
- **Goal:** move from "is the tax data right" to planning support: for any lot, what is planned, what special rules apply, and what hazards exist, with the law cited.
- **Sources:** official layers only (GeoSampa WFS, DataSF), listed with their law in `config/overlays.yml`. SP: OUC planned green areas and street changes (Lei 18.079/2024), ZEIS-3, CONPRESP listings and surroundings, 100-year flood area, contaminated-land register, PEUC notices, planned metro. SF: Special Use Districts, Cultural Districts, historic districts and Article 10 landmarks, Housing Sustainability Districts, Family Zoning Plan lots, 100-year storm flood map.
- **Map:** one toggle per group (planned = dashed, in force = solid, hazard = filled); clicking lists every switched-on overlay at that point with its law and source link. Replaces the lot-level dashed "planned park" outline (the OUC's own polygons are more exact).
- **Validation:** per overlay, lots with >= 50% of their area inside (areas) or touched (lines, points). Plain intersection was dropped: it counts neighbours (heritage: 114 touched vs 52 real).
- **Not published:** the cortiço layer (vulnerable residents identifiable by lot), DataSF pipeline contact fields. Old expropriation decrees (latest validity 2012) and pre-1970 street-widening laws left out: history, not current constraints.
- **Caveats:** a plan is not a built work (OUC works depend on CEPAC auctions); a hazard map has no legal effect by itself; the map is a study tool, not a certificate (certidão) or technical opinion.
- **Revisions after the first run:** popup lists every overlay at the click (invisible always-on copies), not only switched-on groups; legend explains each kind; DataSF link fields that arrive as `{'url': ...}` are unpacked; heritage popups cite the CONPRESP resolution number; SF buffer-type SUDs ("Within 1/4 Mile…", "Fringe Financial Services RUD") left out because they repeat on every lot; street plans count lots crossed by more than 1 m (359), not lots within 1 m (550).
- **Family Zoning Plan check:** our SF zoning and height already carry the approved values (476 of 478 plan lots matched: 330 use and 347 height changes equal "approved", none equal "superseded"). It is shown as a rule in force, not a plan. New height codes like `85//120-R-4` use the base number (85) for far_max.
- **Two park counts:** 95 lots in the OUC intervention polygons (`planned_green` overlay) vs 97 in the parameter blocks (`planned_park` flag). Different official layers of the same law; small edge differences.
- **Link check:** SF links on sfplanning.org open; 53 links on `citypln-m-extnl.sfgov.org` (document vault) timed out from our test machine. Kept as published by DataSF; the city server may be offline or blocking.
- **First cross-readings (to verify, not conclusions):** 91 of 97 planned-park lots lie in the 100-year flood area and 23 hold a PEUC notice; 1,639 of the 5,693 SP lots below their permitted FAR are in the flood area. A potential-only map would point to building there.
