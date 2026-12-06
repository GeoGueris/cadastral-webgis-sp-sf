# Brazil vs United States: what the two cadastres model

Study areas: **Cambuci, São Paulo** (3.92 km², 7,097 lot polygons) and
**Mission, San Francisco** (4.9 km², 7,292 physical lots). Figures from the
scripts in this repository; see `docs/decisions.md` for how each was obtained.

## 1. The core difference: land vs taxable property

| | São Paulo (GeoSampa / IPTU) | San Francisco (DataSF / Assessor) |
|---|---|---|
| What a polygon is | the **land** (lote fiscal) | the **taxable property** (assessor parcel) |
| Condominium | one polygon for the whole condo; the units exist only in the IPTU table | one polygon **per unit**, stacked identical copies of the lot |
| Key | SQL: setor-quadra-lote-dígito (condo units get their own lote number) | APN: block + lot (`blklot`); the physical lot is `mapblklot` |
| Consequence here | built area of the 297 condo polygons must be summed from IPTU units | 12,169 records collapse to 7,292 lots; 979 condo lots hold 4,877 unit records |

SP draws the ground and lists the owners in a table. SF draws what is taxed,
so a 200-unit building is 200 identical polygons. Counting "parcels" without
knowing this compares different things.

## 2. Coverage: lots are not the whole district

Lots cover about **78% of Cambuci** and **67% of the Mission**. The rest is
streets, squares and public land that the fiscal cadastre does not draw as a
taxable lot. SP includes some public areas as non-fiscal polygons (access ways
`V`, municipal `M`); SF leaves most of them out. Any density "per district
area" must say which denominator it uses.

## 3. Coordinates and units

| | SP | SF |
|---|---|---|
| Delivered | SIRGAS 2000 / UTM 23S (EPSG:31983), **CRS not declared by the WFS** | WGS 84 GeoJSON (EPSG:4326) |
| Local standard | UTM (SIRGAS 2000) | CA State Plane zone 3, US survey feet (EPSG:2227) |
| Used to measure here | 31983 | UTM 10N (EPSG:32610), same family and unit as SP |
| Areas in the tax data | m² | sq ft (× 0.09290304 = m²) |

## 4. How much can be built

| | SP | SF |
|---|---|---|
| Measure | coeficiente de aproveitamento (CA) | floor area ratio (FAR) |
| Structure | CA básico (free) and CA máximo (extra bought from the city: outorga onerosa, or CEPAC inside an Operação Urbana) | one basic FAR per district (Table 124); bonuses come from other programs |
| Cambuci / Mission | zone CA max 2 (ZM, ZC) or 4 (ZEIS-3); OUC Bairros do Tamanduateí blocks up to 4 | 1.8 in most residential districts; 3.0 to 7.5 in mixed-use, by height district |
| Housing | CA counts every use | **FAR does not cap residential uses** in R, RC, NC and mixed-use districts (Sec. 124(b)); height and bulk do |
| Overlays | Operação Urbana Consorciada covers the whole Cambuci | height and bulk districts on top of every zoning district |

So "actual vs permitted FAR" means different things: in SP it is a real
ceiling (with a price above the basic CA); in most of the Mission, for
housing, it is not a ceiling at all. The map shows those lots as
"housing not FAR-capped" instead of forcing a comparison.

## 5. Tax base

| | SP | SF |
|---|---|---|
| Value | valor venal from the city's Planta Genérica de Valores (land value per m² by street face) | assessed value under Proposition 13: purchase price, raised at most 2% a year until the next sale |
| Effect | similar lots on the same street have similar values | two identical neighbours can differ a lot, depending on when each was sold |

Assessed values are kept in the analysis layer only and are not published on
the map.

## 6. Access and privacy

| | SP | SF |
|---|---|---|
| Access | WFS for geometry; IPTU as a bulk CSV behind an anti-bot check (manual download) | Socrata API for everything |
| Personal data | IPTU file includes taxpayer names and CPF/CNPJ | no owner names in the roll; exemption fields hint at owner-occupancy |
| What this project does | personal columns are never read into memory | exemption fields dropped |

## 7. Further topic (not built)

Santa Cecília (SP) x SoMa (SF) would sharpen the condominium contrast
(high-rise condos on both sides). Kept as a possible next section.

---
*Student portfolio project. Descriptive comparison of public data; not a legal
opinion on zoning or a property valuation.*
