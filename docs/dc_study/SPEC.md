# pvDesign — DC Block Study module ("Estudio de cableado DC – Bloque tipo")

**Product and technical specification, v1.0 (2026-12-06)**
Owner: Pablo Maqueda (Technical Director, Atlas Renewable Energy). Implementer: programmer agent, repo `pausing/pvDesign` (live at `https://portal.powerlearn.us/pv`).
Baseline inspected: `main` @ `388b71b` (2026-12-05 09:18 UTC-6, "Add plant asset properties, assets list, and Excel roundtrip (#17)"). Read-only inspection; nothing was pushed.

> House rules that apply to code, UI text and exports:
> - The cable level between the combiner box and the sectioning box / ITS is always called **"Nivel 2"** (EN: **"Level 2"**). Don't use any other name for it in code identifiers, UI, Excel, PDF or DXF layer names.
> - Never invent numbers. Every default either comes from a file named in this spec or is `null` and raises a lint item.
> - Excel output has to open in plain Excel: no XLOOKUP, LET, LAMBDA or dynamic arrays.
> - Technical documents (the PDF report and the Excel sheet/column headers) are in **Spanish**. UI defaults to Spanish and has an ES/EN toggle.

---

## 1. Summary

Atlas builds utility-scale PV plants out of a repeated **typical block** ("bloque tipo"). One inverter station (ITS) is fed by about 600 strings. For Mendizábal that is one Sungrow SG8800UD-MV (8.8 MVA at 45 °C) with 592–598 strings × 28 × 655 W. The DC cabling scheme of the block gets fixed early and repeated about 40 times, so a 1 % CAPEX or 0.1 % loss difference per block is worth a lot at plant level. The current workflow is a set of hand-built Excel "memorias" plus a comparison workbook. The 2026-12 review found that workflow error-prone:

| # | Pain point found in the Mendizábal study | What the module does about it |
|---|---|---|
| P1 | Voc was checked at an *average* minimum temperature (2 °C / 2.21 °C) instead of the extreme minimum. The PVsyst weather file itself has −1.8 °C. | `VOC_MAX` check against a selected **extreme** T_min with provenance. Warns if the basis is an average. |
| P2 | 50–51 boxes for 40 inverter DC inputs, with no paralleling defined | `INPUTS` check + explicit paralleling scheme in the template |
| P3 | MPPT current near the limit (1,402.7 A vs 1,435 A) | `MPPT_CURRENT` check with margin; the optimizer balances box→MPPT mapping |
| P4 | Cost table not like-for-like: boxes and conduit missing from the main row, Brazil vs Mexico price column, hand-typed or "ESTIMADO" prices, `#REF!`, "USD/MWp" label on values that are USD/Wp | One BOM engine for every alternative, a price library with region, date, source and `estimated` flag, and lint for missing, estimated, undated or out-of-region prices |
| P5 | PVsyst inputs don't match the study (630 W, DC/AC 1.17, pitch 5.1 m vs 655 W, 1.234/1.246, 5.2 m) | `PVSYST_INCONSISTENT` lint. Energy is taken as a normalized profile (H_eq) and every mismatch is listed. |
| P6 | Orphan strings (6) and duplicate box inserts (2) in the DXF | `ORPHAN_STRINGS` and `DUPLICATE_BOX` lint, with auto-fix proposals |
| P7 | Accented characters broke `.pvdes.json` export | Bug fix M0-1 (RFC 6266/5987 filename) + `NON_ASCII_NAME` lint |

The module is a **5-step wizard** inside the existing ITS Design plant: Import block → Equipment & site → Alternatives → Run → Compare & export. It evaluates any number of alternatives on **CAPEX (USD/block, USD/Wp)**, **DC losses (% at STC, MWh/yr, NPV)** and **compliance**. For combiner-type schemes it can **auto-group strings into boxes** to minimize CAPEX + NPV(losses).

## 2. Goals and non-goals

### Goals
1. G1: Compare 2–12 DC cabling alternatives for one typical block in under 5 minutes of user time, starting from an existing pvDesign block (DXF-imported or grid) or from study tables.
2. G2: Produce like-for-like CAPEX from one BOM rule set and one price library (region, currency, date, source, `estimated` flag).
3. G3: Compute DC losses per segment (I²R at operating temperature), annualize them with a PVsyst hourly profile, and value them as NPV.
4. G4: Run hard compliance checks (Voc at extreme T_min, MPPT window, box/MPPT/input currents, ampacity with derating, voltage drop), each showing its formula, numbers and clause.
5. G5: Optimize string→box grouping and box placement (combiner archetype) for minimum TCO = CAPEX + NPV(losses) under constraints. Deterministic: same input gives the same output.
6. G6: Exports: Excel-compatible `.xlsx` (BOM + comparison), Spanish PDF in the Atlas template, DXF with box assignments, and `.pvdes.json`.
7. G7: Reuse what pvDesign already has (DXF import, `parent_of`, Manhattan lengths, capacitated p-median optimizer, validation panel, Excel round-trip) instead of duplicating it.

### Non-goals (v1)
- MV collection system, AC cabling, earthing, or cable routing over terrain.
- Placing or moving trackers (tracker geometry stays locked, as in the current optimizer).
- Running PVsyst. The module only *reads* a PVsyst hourly export and *suggests* the DC ohmic-loss input.
- Thermal FEM of cables. Ampacity uses tabulated values × correction factors only.
- Multi-block plant optimization (v2: apply a winning block to N blocks with per-block lengths).
- Procurement or quotes workflow. The price library is maintained by hand or by Excel import.

## 3. Personas

| Persona | Needs | Typical session |
|---|---|---|
| **Pablo (Technical Director, approver)** | A defensible "which scheme and why" verdict, sensitivity to Cu/Al price, a Spanish PDF for the project file | Opens the Compare step, checks the ranking and tornado, exports the PDF |
| **PV electrical engineer (Atlas or EPC)** | Fast what-ifs: box size 12/16/18, Cu vs Al, aerial vs buried; compliance flags | Clones an alternative, changes one parameter, re-runs, reads the deltas |
| **Cost / procurement analyst** | Correct regional prices, flags on estimated prices, BOM quantities | Maintains the price library (MX/CL/BR), imports a supplier quote from Excel, re-runs the study |
| **Programmer agent** | An unambiguous spec, fixtures, expected values | Implements the milestones, makes the acceptance tests pass |

## 4. What exists in pvDesign today (reuse map)

Stack: **FastAPI + Pydantic v2** backend (`backend/app`, Python 3.12, `openpyxl`, `ezdxf`), **React 19 + Vite 8 + Tailwind 4 + react-router 7** frontend (`frontend/src`, no chart library). Projects are JSON files under `PVDES_DATA_DIR` (`/data` in prod), served under base path `/pv`, identity via `X-Powerlearn-*` headers behind portal ForwardAuth. Deployed with Dokploy + Nixpacks.

| Existing piece | Location | Reuse in this module |
|---|---|---|
| `Project` → `its_design.blocks[]: ItsPvBlock` (catalog, items, strings, `assignments.parent_of`, `hierarchy.electrical_levels`, `geo_trackers`, `optimize_settings`) | `backend/app/models.py`, `frontend/src/types/project.ts` | Add **`ItsPvBlock.dc_study?: DcStudy`** (optional, backward compatible) |
| `.pvdes.json` import/export | `routers/projects.py` (`/import`, `/{id}/export`) | Unchanged format + new optional key. **Fix the filename bug** (M0-1). |
| DXF import (layers `PV_TRACKERS`, `PV_BLOCKS`, `PV_CB`, `PV_ITS`; EPSG; inspect → preview → apply) | `backend/app/dxf_import.py`, `routers/dxf.py`, `DxfImportDialog.tsx` | Step 1 calls it as is. Adds optional layers `PV_SB`, `DC_N1/N2/N3` (measured lengths) (M1). |
| Electrical levels String → CB → SB → skid; `parent_of` single source of truth | `its_design.py`, `ItsElectricalLevels.tsx` | Alternatives store their own `parent_of` snapshot; "Apply to block" writes it back |
| Manhattan cable length from string start point to box | `its_connections.py`, `its_optimize.py` (`manhattan_to_point`, `_demands_for_strings`) | N1 route lengths for the `geometry` length source |
| Capacitated p-median optimizer (k-means++ / row-sweep restarts, capacitated assignment with swaps, L1-median relocation, snap candidates, seed) | `its_optimize.py` (`locate_and_assign`, `assign_capacitated`, `optimize_block`) | Optimizer stage 1: pass an **effective cost per metre** (CAPEX + NPV of losses). Add the current and input constraints. |
| Validation panel (`ItsWarning{code, level: info/warn/fail}`) | `its_design.validate_block`, `ItsValidationPanel.tsx` | Lint uses the same `info/warn/fail` levels and the same component style |
| Excel round-trip (openpyxl) | `its_connections.py`, `its_assets.py` | Price-library import/export, study xlsx export |
| Grouping canvas (colored by parent, orphans highlighted) | `ItsConnectionCanvas.tsx`, `GeoCanvasLayer.tsx` | Read-only preview of each alternative's grouping in steps 3–5 |

Previous extraction outputs (box): 9 `.pvdes.json` + an app-ready DXF + a parameter workbook. They are copied to `fixtures/mendizabal/`.

## 5. Happy path: the 5-step wizard

Route: `/pv/its/:id/dc-study/:step` with `step ∈ {import, equipment, alternatives, run, compare}`. New nav tab **"Estudio DC"** in `AppShell` after "Grouping". The study is per block (selected block id in the query string, defaulting to the first block).

```mermaid
flowchart LR
  A[1 Importar bloque<br/>Import block] --> B[2 Equipos y sitio<br/>Equipment & site]
  B --> C[3 Alternativas<br/>Define alternatives]
  C --> D[4 Calcular<br/>Run]
  D --> E[5 Comparar y exportar<br/>Compare & export]
  E -- "clone / tweak" --> C
  E -- "Aplicar al bloque" --> G[(ItsPvBlock.parent_of + items)]
  A -. lint .-> L{{Lint panel}}
  B -. lint .-> L
  C -. lint .-> L
  D -. lint .-> L
```

1. **Importar bloque.** Use the current block, import a DXF (existing dialog), or import a `.pvdes.json`. The app shows trackers, strings, boxes, ITS, EPSG and DC/AC. Lint runs immediately (orphans, duplicates, non-ASCII names, EPSG missing). One-click fixes: "Asignar huérfanos a la caja más cercana con capacidad" (assign orphans to the nearest box with capacity) and "Eliminar duplicados" (remove duplicates).
2. **Equipos y sitio.** Module electrical data (prefilled from the block catalog `module` spec), inverter station, box types, cable catalog (R20 from the IEC 60228 table, ampacity source), site temperatures with **T_min basis selector** (candidates with provenance), design rules (current rule IEC/NEC-NOM, voltage-drop limits), economics (energy price, discount rate, life, escalation, degradation), and energy profile (upload a PVsyst hourly CSV/XLSX → H_eq). The price library and region are chosen here too.
3. **Alternativas.** Pick templates (the 8 study schemes + "Bloque DXF"). Each alternative has a length source: `geometry` (computed from the block, optionally optimized) or `manual_table` (paste or import segments, e.g. from a study memoria). Alternatives can be cloned, renamed and locked.
4. **Calcular.** "Calcular todo" evaluates every alternative (fast, synchronous). "Optimizar" runs the TCO optimizer per combiner alternative as a background job with a progress bar. Results are cached by `inputs_hash`.
5. **Comparar y exportar.** Ranking table, CAPEX-vs-losses scatter, stacked CAPEX bars, tornado, per-alternative drill-down (BOM, segments, compliance, grouping map). Exports: xlsx, PDF, DXF, `.pvdes.json`. "Aplicar al bloque" writes the chosen grouping into the block (with confirmation and undo through the existing autosave history).

## 6. UI wireframes

All screens: left = wizard stepper with a status dot per step (grey = not started, green = OK, amber = warnings, red = fail). Right = a collapsible **Lint** drawer showing counts by severity. Header has an ES/EN toggle. Colors follow the app theme. Atlas colors are used only in the PDF.

### 6.1 Step 1 – Importar bloque
```
┌ Estudio DC ▸ 1 Importar bloque ───────────────────────────────────────────────┐
│ Fuente:  (•) Bloque actual [MEN Bloque Tipo ▾]  ( ) DXF…  ( ) .pvdes.json…      │
│ ┌──────────── Mapa (GeoCanvasLayer, solo lectura) ───────────┐ ┌ Resumen ─────┐ │
│ │  trackers coloreados por caja; huérfanos en rojo           │ │ Trackers 154  │ │
│ │  cajas CB/C&SB/SB, ITS                                     │ │ Strings  598  │ │
│ │                                                            │ │ kWp 10 967.3  │ │
│ └────────────────────────────────────────────────────────────┘ │ DC/AC 1.246   │ │
│                                                                │ EPSG 32614 ⚠  │ │
│ Lint: ✖ 1  ⚠ 3  ℹ 2   [Corregir huérfanos] [Eliminar duplicados] └──────────────┘ │
│                                                         [Siguiente ▸]           │
└───────────────────────────────────────────────────────────────────────────────┘
```

### 6.2 Step 2 – Equipos y sitio (tabs)
```
[Módulo] [Inversor/ITS] [Cajas] [Cables] [Sitio] [Reglas] [Economía] [Energía] [Precios]
Módulo:  Pmp 655 W | Vmp 41.08 | Imp 15.94 | Voc 49.82 | Isc 16.62 | αIsc +0.050 %/°C
         βVoc −0.20 %/°C ⚠ (memoria; BD: −0.23/−0.25)  βVmp [   ] ⚠ falta  Bifacial ☑ factor 1.10
Sitio:   T mín diseño:  ( ) Récord [   ] ( ) ASHRAE extrema [   ] (•) TMY −1.8 °C ( ) Promedio 2.21 °C ⚠
         → "Voc máx 28 mód = 1 469.7 V (βVoc −0.20 %/°C, −1.8 °C) ≤ 1 500 V ✓  margen 2.0 %"   (live)
Energía: [Subir CSV/XLSX PVsyst horario]  → H_eq 1 339.1 h · Pnom 459.681 MWp · ⚠ 630 W / DC/AC 1.17 / pitch 5.1
Precios: Biblioteca [MEN COSTOS REF ▾]  Región [MX ▾]  12 precios ESTIMADOS ⚠  Fecha: — ⚠
```
Each numeric field has a provenance chip (datasheet / archivo / DXF / PVsyst / usuario / por defecto). Hovering it shows file and cell.

### 6.3 Step 3 – Alternativas
```
┌ Plantillas ─────────────────┐  ┌ Alternativas del estudio ───────────────────────────────────┐
│ ☑ OP1  ITS E-O CFE          │  │ ID     Nombre            Arquetipo    Longitudes   Cajas  🔒  │
│ ☑ OP2.1 Cu/Cu aéreo         │  │ OP2.2  Al/Al aéreo        combiner    geometría    40     ☐  ⧉ ✎ 🗑 │
│ ☑ OP2.2a Al/Al ≤12          │  │ OP3.1  Al continuo+arnés  harness_bus tabla manual 40    ☐  ⧉ ✎ 🗑 │
│ ☑ OP3.1 Al continuo+arnés   │  │ OPT_DXF Bloque de Pablo   combiner    geometría    40     ☑  ⧉ ✎ 🗑 │
│ … [+ Desde plantilla]       │  └──────────────────────────────────────────────────────────────┘
└─────────────────────────────┘  Editor (✎): niveles N0–N3 {material, secciones permitidas, instalación},
                                 tipo de caja, máx strings/caja, paralelo (none/sb_merge/y), overrides de reglas/precios.
                                 Tabla manual: pegar desde Excel [Nivel | De | A | L ruta m | Strings aguas abajo | Sección | Material | Instalación].
```

### 6.4 Step 4 – Calcular
```
[Calcular todo]  [Optimizar seleccionadas]  Semilla [1]  Presupuesto [20 s/alt]
OP2.2   ✓ evaluada 0.4 s    TCO 1.53 M      ⚠ 2
OP2.2a  ⟳ optimizando 62 % (k=48…52, caja 12)   mejor TCO actual …
OPT_DXF ✓ evaluada 0.6 s    ✖ ORPHAN_STRINGS (6)
```
(The numbers above are layout examples, not expected values.)

### 6.5 Step 5 – Comparar y exportar
```
┌ Ranking (orden: TCO ▴) ───────────────────────────────────────────────────────────────────────────┐
│ #  Alt     CAPEX USD   USD/Wp   Pérd. STC %  MWh/año  VPN pérd.  TCO     ΔV máx %  Cumple  Precios ⚠│
│ 1  …                                                                                             │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
┌ CAPEX vs pérdidas (scatter, frontera Pareto) ┐ ┌ CAPEX apilado por categoría ┐ ┌ Tornado (alt. líder) ┐
└──────────────────────────────────────────────┘ └─────────────────────────────┘ └──────────────────────┘
Detalle ▸ [BOM] [Segmentos] [Cumplimiento] [Mapa] [Supuestos]
Exportar: [Excel .xlsx] [PDF informe] [DXF] [.pvdes.json]      [Aplicar al bloque…]
```
Charts are hand-written SVG React components (`frontend/src/components/dcstudy/charts/*.tsx`), so no new chart dependency is needed. Every chart has a table fallback.

## 7. Data model

The authoritative definitions are in **`schemas/types.ts`** (TypeScript, units in field names) and **`schemas/dc_study.schema.json`** / **`schemas/price_library.schema.json`** (JSON Schema 2020-12). Mirror them in Pydantic v2 in `backend/app/dc_study/models.py`.

### 7.1 Placement and persistence
- `ItsPvBlock.dc_study: Optional[DcStudy] = None` (Python) and `dc_study?: DcStudy | null` (TS). Add the same field to `ItsBlockPatch`. Old `.pvdes.json` files load unchanged.
- **Price libraries are global**, stored in `PVDES_DATA_DIR/price_libraries/{id}.json` with an index file like `storage.py` uses. On every run, the price items used are copied into `dc_study.price_snapshot`. A report is therefore reproducible even if the library changes later.
- **Ampacity tables** are global too (`PVDES_DATA_DIR/ampacity_tables/{id}.json`) and are referenced by id from `CableType.ampacity.table_id`.
- `results[]` are stored with the study (they are small, about 50–200 kB). `inputs_hash` = SHA-256 of the canonical JSON (sorted keys, no whitespace) of {study minus results, block geometry subset, price snapshot}.
- Seed data: `schemas/alternative_templates.json` (8 study templates + `OPT_DXF`, 7 box types) and `schemas/conductors_iec60228.json` (R20 + α20). These ship in `backend/app/dc_study/seed/`.

### 7.2 Key entities (summary)
`DcStudy` = {module, station, box_types[], cable_types[], ampacity_tables[], site, rules, economics, energy, alternatives[], results[], sensitivity, price_library_id, price_snapshot[], region}.
`Alternative` = {template_id, length_source: geometry | manual_table, parent_of snapshot, box_positions, box_to_input, manual_segments[], overrides, locked}.
`Segment` = {level N0–N3, from, to, route_length_m (one-way), poles (2), parallel, conductor, section_mm2, installation, strings_downstream, trench_group_id}.
`AlternativeResult` = {strings, dc_kwp, dc_ac, boxes_by_type, capex_total, capex_per_wp, capex_by_category, loss_stc_w/pct, loss_annual_mwh/pct, npv_losses, tco, vd_max_path_pct, compliance[], bom[], segments[], lint[], feasible, inputs_hash}.

### 7.3 Units (non-negotiable)
Field suffixes carry the unit: `_m`, `_mm2`, `_a`, `_v`, `_w`, `_kw`, `_kwp`, `_kwh`, `_mwh`, `_c`, `_ohm_per_km`, `_pct` (0–100), `_pu` (0–1), `_per_c` (1/°C, e.g. −0.0025). Money fields are in `economics.currency`. Money per Wp is labelled **"USD/Wp"**, never "USD/MWp".

## 8. Price library

- `PriceItem` = {key, category, description (ES), unit, **region (MX/CL/BR/OTHER)**, **currency**, material_per_unit, labor_per_unit, **price_date**, **estimated**, **source {file, cell, supplier, quote_ref, note}**, match{conductor, section_mm2, level, box_inputs, box_kind, harness_strings, trench_circuits}}.
- **Resolution order** for a BOM line: (1) the alternative's `price_overrides[key]`, (2) an item with the same `match` and `region == study.region`, (3) the same `match` in another region → used, flagged `PRICE_OTHER_REGION` (warn), and shown in the BOM with the region used, (4) none → quantity is still shown, cost is 0, flagged `PRICE_MISSING` (fail; ranking is marked incomplete).
- Currency: a line in another currency is converted with `fx_to_usd`. If the FX rate is missing, the result is `FX_MISSING` (fail).
- UI: an editable table with filters, Excel import/export (same openpyxl pattern as `its_assets.py`: stable `key` column, preview/diff, create/delete optional). Yellow chip for `estimated`, grey chip for undated.
- **Seed fixture**: `fixtures/mendizabal/price_library.json` has 195 rows: COSTOS REF material + labour for MX, CL and BR (65 items × 3 regions), with 12 rows flagged `estimated` (Al solar cable 6/10/16 mm² and HDPE 3" conduit, ×3 regions, marked yellow / "ESTIMADO" in the workbook). It also contains `study_prices_as_used`, the unit prices the study's cost rows actually used (`Bloques Tipo!G`). In those, cable prices are typed-in values (e.g. Cu 500 mm² 139.55, Al 500 mm² 14.68 → ratio 9.51). Non-cable prices are looked up from COSTOS REF column H (the Brazil base). This is the evidence for pain point P4. COSTOS REF itself gives Cu/Al 500 mm² = 3.38 (BR material + labour).
- `price_date` is `null` for all seed rows (the workbook is undated), which raises `PRICE_UNDATED` (info) until Pablo or Procurement dates them.

## 9. Calculation engine (backend `backend/app/dc_study/engine.py`, pure functions)

Notation: N_s = modules per string (28). n = strings downstream of a segment. Subscript STC = datasheet value at 25 °C / 1000 W/m². Coefficients are per °C as fractions (−0.0025 = −0.25 %/°C).

### 9.1 String sizing, voltage
1. **Voc at extreme minimum temperature** (dawn, cell ≈ ambient):
   `Voc_max = N_s · Voc_STC · [1 + β_Voc · (T_min − 25)]`
   Check: `Voc_max ≤ min(V_dc,max,inverter, V_max,module, V_rated,box, U_dc,cable)`. Code `VOC_MAX`, severity fail. Clause: IEC 62548 (max PV array voltage corrected for the lowest expected cell temperature) and NEC 690.7(A) / NOM-001-SEDE Art. 690-7: **clause numbers TBD, verify against the editions Atlas uses**.
   Also report `T_min_allow = 25 − (V_lim / (N_s·Voc_STC) − 1) / |β_Voc|` and `N_s,max = floor(V_lim / (Voc_STC·[1 + β_Voc(T_min − 25)]))`.
   If `site.t_min_basis ∈ {average_min, user-with-average-provenance}`, raise `TMIN_NOT_EXTREME` (warn). If the basis is `tmy_min`, raise info: "TMY no es extremo".
   Bifacial gain does not change Voc materially and is ignored here (documented).
2. **Vmp at maximum cell temperature vs MPPT window**:
   `Vmp_min = N_s · Vmp_STC · [1 + β_Vmp · (T_cell,max − 25)] − ΔV_path,max(at I_vd)`
   with `T_cell,max` = `site.t_cell_max_c`, otherwise the PVsyst `TArray` max, otherwise `T_amb,max + delta_t_cell_c` (if none are given → `TCELL_MISSING`, fail). If `β_Vmp` is null, use `γ_Pmp` as a proxy (`MODULE_VMP_COEF_PROXY`, warn). If both are null → fail.
   Checks: `Vmp_min ≥ V_mppt,min` (fail) and `Vmp_min ≥ V_start` (warn). Also `Vmp_max = N_s·Vmp_STC·[1 + β_Vmp(T_min − 25)] ≤ V_mppt,max` (warn).

### 9.2 Currents
- Design string current: `I_sc,bif = Isc_STC · f_bif` (f_bif = `bifacial_current_factor`, study 1.1). Optional temperature uplift `· [1 + α_Isc (T_cell,max − 25)]` (off by default, toggle in Rules).
- Sizing current per circuit with n strings: `I_design = n · I_sc,bif · Π current_factors`.
  - `IEC_62548`: factors `[1.25]`. NEC/NOM style: `[1.25, 1.25]` (NEC 690.8(A)(1) maximum circuit current 1.25·Isc, then 690.8(B) conductor 1.25 × that; NOM-001-SEDE 690-8 mirrors it). **Clause numbers: verify against edition.**
- Voltage-drop / loss current: `I_vd = n · Imp_STC` (`vd_current_basis = impp_stc`, which matches the study: 255.04 A = 15.94 × 16), or `· f_bif` if `impp_stc_x_bif` is chosen.
- **Box**: `n · I_sc,bif · Π factors ≤ rated_current_a` (`BOX_CURRENT`, fail). If `rated_current_a` is null → `BOX_RATING_MISSING` (warn) and the check is skipped. `n ≤ inputs` (`BOX_INPUTS`, fail).
- **String fuse** (when the box has string fuses): within the module's `max_series_fuse_a` and ≥ the design current (`FUSE_RANGE`, warn). The exact IEC 62548 fuse window (commonly quoted as 1.5·Isc ≤ In ≤ 2.4·Isc) is **TBD, verify**.
- **MPPT current**: for each MPPT m, `Σ_{boxes→m} n_b · Imp_STC · f_bif ≤ imax_per_mppt_a` (`MPPT_CURRENT`, fail; warn when margin < 3 %). This is the study's method (Impp × 1.1 × 80 = 1,402.7 A vs 1,435 A → 97.7 %). If `isc_max_per_mppt_a` is set, also check `Σ n_b · I_sc,bif`.
- **Station**: `Σ all · I_sc,bif ≤ isc_max_station_a` (warn).
- **Inputs**: feeders into MPPT m ≤ `dc_inputs_per_mppt`, and total feeders ≤ `dc_inputs_total`. If boxes > inputs and the template's `paralleling.mode = none` or `rules.allow_parallel_feeders_per_input = false` → `BOXES_GT_INPUTS` (fail). With `sb_merge` or `y_connector`, the merged circuit is checked as one feeder against the input fuse (`input_fuse_a`) and ampacity.

### 9.3 Ampacity with derating
`I_z = I_0(method, conductor, insulation, section) · k_θ · k_g · k_ρ · k_other ≥ I_design` (`AMPACITY`, fail)
- `I_0` comes from `CableType.ampacity` (manufacturer value or a row of an imported `AmpacityTable`). **The app ships no standard ampacity values**: the tables are copyrighted and must be transcribed or imported by the user (Excel template provided). If missing → `AMPACITY_MISSING` (warn) and the check is skipped.
- `k_θ`: ambient (air) or ground temperature correction. `k_g`: grouping (number of circuits in the trench or messenger bundle, taken from `trench_group_id` counts). `k_ρ`: soil thermal resistivity (buried). `k_other`: user factor (e.g. solar radiation on aerial cable).
- References: IEC 60364-5-52 Annex B (current-carrying capacity tables and correction factors for ambient temperature, ground temperature, soil resistivity and grouping; commonly Tables B.52.14–B.52.17 in the 2009 edition: **verify table numbers against the edition used**). NOM-001-SEDE Art. 310-15 (ampacity tables 310-15(b)(16)/(17) and correction/adjustment factors): **edition (2012 or later) and table numbering TBD**. For PV string cable, use the manufacturer rating for EN 50618 cables.

### 9.4 Conductor resistance
`R_T = R_20 · [1 + α_20 · (T_c − 20)]` [Ω/km]. α_20 Cu = 0.00393/°C, Al = 0.00403/°C. R_20 = maximum DC resistance from IEC 60228 (class 2 stranded, class 5 flexible) or a datasheet. The seed table is `schemas/conductors_iec60228.json` (**values must be verified against the standard before release; manual gate**).
`T_c`: `fixed` (default 70 °C, which matches the review: Al 500 mm² R70 = 0.0605 × (1 + 0.00403·50) = 0.07269 Ω/km), or `from_load`: `T_c = T_amb + (T_max,insul − T_amb,ref) · (I/I_z)²` (v2, needs I_z). DC → no skin or proximity effect.

### 9.5 Voltage drop and losses per segment
For a 2-pole circuit with one-way route length L (m), p parallel conductors per pole and section s:
- `R_seg = 2 · (L/1000) · R_T / p` [Ω] (loop resistance; `poles = 1` → factor 1)
- `ΔV_seg = R_seg · I_vd` [V], `ΔV_seg% = ΔV_seg / V_ref · 100`, `V_ref = N_s · Vmp_STC` (1,150.24 V)
- `P_loss,seg = R_seg · I_vd²` [W] at STC
- Path drop: for every string, `ΔV_path% = Σ ΔV_seg%` along string → ITS. Checks: per level (`VD_LEVEL`, warn) and path max (`VD_PATH`, fail when `rules.vd_max_pct_path` is set; else `VD_LIMIT_MISSING`, warn).
- Harness-bus N1 (tapered continuous cable): split the bus into sub-segments between consecutive taps. Each sub-segment carries `I_vd = n_upstream · Imp_STC`, and the section is chosen per sub-segment.
- **Worked check (acceptance)**: Nivel 2 Al 500 mm², L = 541.4 m, 16 strings → I = 255.04 A, R_seg = 2·0.5414·0.07269 = 0.07871 Ω, ΔV = 20.1 V = **1.75 %**. With 12 strings → 15.1 V = **1.31 %**. At 475.4 m → 1.53 % / 1.15 %. At 508.4 m → 1.64 % / 1.23 %. (L = DXF CB→SB distances, see §17.)
- Block totals: `P_loss,STC = Σ_seg P_loss,seg`. `loss_stc_pct = P_loss,STC / (n_strings · N_s · Vmp_STC · Imp_STC) · 100` (reference = MPP power at STC of the block, with the same current basis as I_vd).

### 9.6 Annual energy loss
- **Method A, loss-factor hours (MVP)**: `E_loss = P_loss,STC · H_eq / 1000` [kWh], where `H_eq = Σ_h (P_h / P_dc,nom)²` [h] over 8,760 h. P_h = PVsyst `EArray` (kW) and P_dc,nom = the PVsyst DC nameplate (kWp; from the variant or user-entered). Rationale: at near-constant string voltage, I_h ∝ P_h, so I²R scales with (P_h/P_nom)². EArray already includes inverter clipping effects on the array operating point.
  - Mendizábal fixture: `H_eq = 1,339.12 h` from the 8,760-row file, with P_nom 459,681 kWp taken from the variant name. PVsyst's own `OhmLoss` = 1.50 % of (EArray + OhmLoss), i.e. PVsyst used its default-like ohmic input. The app shows this next to its computed `loss_stc_pct` and suggests that value as the PVsyst "DC wiring loss at STC" input.
  - `loss_annual_pct = E_loss / (Σ_h P_h + E_loss) · 100`.
- **Method B, hourly (v2)**: `E_loss = Σ_h P_loss,STC · (P_h/P_nom)² · [R(T_c,h)/R(T_fixed)]`, with `T_c,h` from `T_Amb,h` + load-dependent rise.
- Import: PVsyst hourly CSV **or** XLSX. Detect the header row by finding `date` and the `EArray` column. Units row below the header. Accept `;`/`,` separators and decimal comma. Require 8,760 rows (8,784 leap → warn). Store `H_eq`, `full_load_hours`, `T_Amb` min/max, `TArray` max/min-daylight, `OhmLoss`, and the simulation variant text.
- `PVSYST_INCONSISTENT` (warn): compare the variant text and user inputs against the study (module W, DC/AC, pitch). In the fixture: 630 W vs 655 W, 1.17 vs 1.246, 5.1 m vs 5.2 m, and a plant-level run (459.681 MWp) rather than one block.

### 9.7 NPV of losses
`NPV_loss = Σ_{y=1..N} E_loss,1[MWh] · (1 − d)^{2(y−1)} · c_1 · (1 + e)^{y−1} / (1 + r)^y`
with c_1 = energy price (currency/MWh), e = escalation, r = discount rate, d = module degradation (losses scale with I², hence the 2(y−1) exponent), N = life. All five are required; null → `ECON_MISSING` (fail, run blocked). `TCO = CAPEX_total + NPV_loss`.

### 9.8 BOM quantities and CAPEX roll-up
Quantities are built per alternative from segments, boxes and strings. Each `BomLine.rule` stores the human-readable rule.

| Item | Quantity rule |
|---|---|
| Cable (per level, conductor, section, installation) | `Σ_seg route_length_m · poles · parallel · (1 + slack_pct/100) + 2 · poles · parallel · termination_tail_m` [m] |
| N0 string jumper / module extension | per template: `strings × L_n0` (L_n0 user input, default null → `QTY_PARAM_MISSING` info) |
| Harnesses (harness_bus) | one per string, by harness type (1/2/3/4-string) as configured (study OP3.1: 592 = one per string) |
| Connectors (MC4 pairs) | `strings × connectors_per_string` (param) + 2 per harness tap |
| Fuses | `strings × fuses_per_string` (1 or 2, param) in CB/C&SB; 2 per SB output |
| Boxes | count by `BoxType` |
| Messenger (aerial) | `Σ` length of aerial routes (shared runs counted once via `trench_group_id`) [m]; brackets ("mano francesa") = `ceil(length / pile_spacing_m)` (param); extra posts ("hinca") per crossing (param) |
| Trench (buried) | length of each `trench_group_id` route, priced by trench type for its circuit count (`match.trench_circuits`; the seed library has 1–15 circuits) |
| Conduit / HDPE | buried_conduit length × conduits per circuit (param) |
| Labour | `labor_per_unit` of every line (MO). Extra labour items (`category: labor`) per template if defined |

`CAPEX_total = Σ_lines q · (material + labor) · (1 + contingency_pct/100)`. `capex_per_wp = CAPEX_total / (dc_kwp · 1000)`. `capex_by_category` drives the stacked bar chart.

### 9.9 Geometry → segments (length_source = geometry)
- N1 (combiner): one segment per string, from the string start point (existing rule: the module end of the tracker cell nearest its box) to the box, Manhattan (`its_connections.manhattan_polyline`). The study's N1 sections are banded by length (6/10/16 mm²). The engine picks the **smallest allowed section that passes ampacity and the N1 voltage-drop limit, then increases the section while TCO decreases** (economic sizing).
- N2: box → SB (or → ITS), Manhattan from box anchor to SB anchor. N3: SB → ITS. If a DXF has measured polylines on `DC_N1/DC_N2/DC_N3`, use the measured lengths per circuit instead (matched by end-point proximity ≤ 2 m), and report Manhattan vs measured.
- Shared routes: segments whose Manhattan paths overlap on the same corridor (same x or y within 1 m, overlapping extent) get the same `trench_group_id` for grouping factors and trench/messenger counting. MVP may use a simpler rule: group by (box column, ITS approach road) – document what was done.

### 9.10 Manual table (length_source = manual_table)
Paste or import rows `[nivel, de, a, longitud_ruta_m, strings_aguas_abajo, conductor, seccion_mm2, instalacion, paralelo, grupo_zanja]`. This reproduces study alternatives that have no DXF (OP1–OP3.2). Quantities can alternatively be entered as aggregates per level (total m per section). In that case ΔV uses a user-given "worst run" row and losses use `Σ L·I²` rows (`MANUAL_AGGREGATE`, info).

### 9.11 DC/AC and block KPIs
`dc_kwp = strings · N_s · Pmp / 1000`. `dc_ac = dc_kwp / S_rated(ac_power_basis_temp_c)`. Fixture: 598 → 10,967.32 kWp, 1.2463 at 8,800 kVA. 592 → 10,857.28 kWp, 1.2338.

### 9.12 Determinism and numerics
Use float64 and stable sort by id everywhere. Round only for display and export (lengths 0.1 m, money 0.01, % 0.01). `inputs_hash` identifies a result. Re-running unchanged inputs must give a byte-identical `AlternativeResult` JSON, excluding `run_id` and timestamps.

## 10. Optimizer (combiner archetype; `backend/app/dc_study/optimize.py`)

**Decision variables:** tracker (or string, if `allow_split_tracker`) → box assignment, box positions (snap candidates from `its_optimize.snap_candidates`), box type per box (from `box_types_allowed`), box count k, box → SB / MPPT input mapping, section per segment.

**Objective:** minimize `J = CAPEX(BOM) + NPV_loss + M · Σ violations` (M large; feasible solutions always beat infeasible ones).

**Constraints:** strings per box ≤ inputs and ≤ `max_strings_per_box`. Box current ≤ rating (when known). Feeders per MPPT ≤ `dc_inputs_per_mppt`, total ≤ `dc_inputs_total` (or paralleling as declared). Σ MPPT current ≤ `imax_per_mppt_a`. Path ΔV ≤ limit. Ampacity per segment. Tracker geometry is locked (re-use `lock_tracker_geometry`).

**Algorithm (deterministic, seed default 1):**
1. **Linearized N1 cost.** String current is fixed, so the cost of one string-to-box metre is `c_N1 = price_per_m(s)·poles·(1+slack) + NPV_per_W · 2·R_T(s)/1000 · I_vd,str²`, where `NPV_per_W = H_eq/1000 · Σ_y (…)` (the factor from 9.7 per W of STC loss). Pass `c_N1` as `string_cable_cost_per_m` to the existing `locate_and_assign`.
2. **Outer enumeration.** For each allowed box type t (capacity C_t) and `k ∈ [ceil(n_strings / C_t), ceil(n_strings / C_t) + extra_boxes]`, also bounded by `dc_inputs_total × feeders_per_input`, run the existing capacitated p-median (k-means++ + row-sweep restarts, capacitated assignment with swaps, L1 median relocation, snap) with demands at tracker granularity and current capacity `C_t · I_sc,bif · Π factors` when the rating is known.
3. **Downstream sizing.** For each box b with n_b strings and L_b to its SB/ITS, pick section `s* = argmin_s { price(s)·L_b·2 + NPV(R_seg(s)·I_vd,b²) }` subject to ampacity and the remaining ΔV budget. This is closed-form per box.
4. **MPPT mapping.** First-fit-decreasing by box current into MPPTs (capacity = inputs per MPPT and `imax_per_mppt_a`), then pairwise swaps to minimize the maximum MPPT loading. Box ids are tie-breaks for determinism. If infeasible → try the next k, or report `MPPT_INFEASIBLE`.
5. **Local search.** Move or swap boundary trackers between adjacent boxes (neighbors = 3 nearest boxes by L1). Accept a change if ΔJ < −1e-6. Stop when there is no improvement or after `max_iter` (default 2,000). A wall-clock budget is only a safety net: if it hits, the result is flagged `truncated: true`. Iteration caps decide results, never time.
6. **Output.** The best (t, k) plus the Pareto set {(CAPEX, NPV_loss)} over all (t, k) tried. Store as a new alternative variant `"{id}-opt"` (the original stays unchanged unless the user clicks "Reemplazar").

**Harness-bus archetype (v2):** route a continuous bus along each tracker row pair to a TB&SB at the road end, taper sections by cumulative current (`allowed_sections_mm2`), and choose bus breakpoints (strings per TB&SB) by dynamic programming along the row (minimize CAPEX + NPV per row; this is exact for a chain). MVP evaluates harness-bus alternatives from `manual_table` only.

**Performance budget:** 600 strings, 154 trackers, 3 box types × 6 k values → ≤ 20 s per alternative on the 4 GB VPS. Runs as a background job (`asyncio` task + in-memory job registry, progress via polling `GET /jobs/{id}`). One job per study at a time.

## 11. Validations / lint catalogue

Shown in the Lint drawer and in each export ("Observaciones"). The format `{code, severity, message_es, message_en, asset_ids, fix_hint, auto_fixable}` extends the existing `ItsWarning`.

| Code | Severity | Trigger | Auto-fix |
|---|---|---|---|
| ORPHAN_STRINGS | fail | string without parent (fixture: 6, trackers MEN-T006 with 2 and MEN-T154 with 4) | assign to nearest box with capacity |
| DUPLICATE_BOX | fail | two boxes of the same kind within 0.5 m or with the same name (raw DXF: 2 at E331408.4/331413.6 N3150215.5) | delete the later one, re-point children |
| BOXES_GT_INPUTS | fail | feeders > DC inputs with no declared paralleling (study: OP2.1a 51, OP2.2a 50, OP3.1a 51 vs 40) | suggest an `sb_merge` template |
| STRING_COUNT_MISMATCH | warn | strings in alternative ≠ block strings (OP2.2a box mix totals 586 vs 592) | – |
| NON_INTEGER_STRINGS | fail | DC power / string power not an integer (e.g. 10.771 MWp / 18.34 kWp = 587.3 strings) | – |
| BOX_INPUTS | fail | strings in box > inputs | – |
| BOX_RATING_MISSING | warn | box type without rated current | – |
| MPPT_CURRENT | fail / warn(<3 %) | see 9.2 | optimizer re-maps |
| VOC_MAX | fail | see 9.1 | – |
| TMIN_NOT_EXTREME | warn | T_min basis = average | pick another candidate |
| VMP_MIN_MPPT / VMP_START | fail / warn | see 9.1 | – |
| AMPACITY / AMPACITY_MISSING | fail / warn | see 9.3 | upsize section |
| VD_PATH / VD_LEVEL / VD_LIMIT_MISSING | fail / warn / warn | see 9.5 | upsize section |
| PRICE_MISSING | fail | BOM line without price | – |
| PRICE_ESTIMATED | warn | line priced with `estimated = true` (seed: Al solar 6/10/16, HDPE 3") | – |
| PRICE_OTHER_REGION | warn | price from region ≠ study region (e.g. BR base used for MX) | – |
| PRICE_UNDATED / PRICE_STALE | info / warn | date null / older than 180 days (configurable) | – |
| FX_MISSING | fail | currency ≠ library currency without FX | – |
| PVSYST_INCONSISTENT | warn | PVsyst variant vs study inputs (W, DC/AC, pitch, scope) | – |
| TCELL_MISSING / MODULE_VMP_COEF_PROXY | fail / warn | see 9.1 | – |
| CABLE_NONSTANDARD_SECTION | warn | section not in the IEC 60228 seed table for that conductor/class (e.g. Al 6 mm²) | – |
| NON_ASCII_NAME | warn | project, block, alternative or box names with non-ASCII characters (they break the Content-Disposition filename and some CAD tools) | transliterate (Ó→O) |
| EPSG_UNCONFIRMED | info | EPSG inferred, not confirmed (fixture 32614) | – |
| DXF_LAYER_SUSPECT | info | block boundary on a non-boundary layer (fixture: "13 STRINGS") or legacy block names ("Master Copiapo") | – |
| ECON_MISSING | fail | any economics field null | – |
| SLACK_ZERO / QTY_PARAM_MISSING | info | quantity parameters left at 0/null | – |
| MANUAL_AGGREGATE | info | manual alternative given as aggregates | – |
| LABEL_UNIT | info (export self-check) | any header containing "USD/MWp" when the value is per Wp | – |

## 12. Comparison dashboard and sensitivity

- **Ranking table** (sortable, default TCO ascending; infeasible rows last with ✖). Columns: alternative, archetype, strings, kWp, DC/AC, boxes (by type), feeders/input max, CAPEX, USD/Wp, CAPEX Δ vs best, loss STC %, loss MWh/yr, NPV losses, TCO, TCO Δ, ΔV max %, MPPT margin %, compliance (✓/⚠/✖ counts), estimated-price share of CAPEX %.
- **Charts** (SVG): (1) CAPEX vs NPV_loss scatter with iso-TCO lines and Pareto front; (2) CAPEX stacked by category per alternative; (3) loss by level (N0–N3) per alternative; (4) tornado.
- **Tornado** for the leading alternative and for "rank flip" detection. Default parameters and ranges: Cu price ±30 %, Al price ±30 %, energy price ±30 %, discount rate ±2 pp, H_eq ±10 %, labour ±20 %, slack 0→5 %, T_min −5 °C (feasibility only). **These ranges are UI defaults, not engineering data; the user can edit them.** Each bar shows TCO low/high with the BOM fixed. Rank flips are shown as markers. Also computed: the **break-even Cu/Al price ratio** at which the best Cu alternative ties the best Al alternative (bisection on a Cu price multiplier).
- Feasibility flips: re-evaluate compliance with T_min − 5 °C and list alternatives that become infeasible (`VOC_MAX`).

## 13. Exports

| Export | Content | Tech |
|---|---|---|
| **Excel `.xlsx`** (`Estudio_DC_{bloque}_{fecha}.xlsx`) | Sheets: `Resumen` (ranking), `Supuestos` (module, ITS, site, rules, economics, energy, with provenance), `Precios` (snapshot with region/date/source/estimated), `Cumplimiento` (all checks with formula strings), `BOM_{alt}` (one per alternative), `Segmentos_{alt}`, `Sensibilidad`, `Observaciones` (lint). Plain values + simple SUM formulas only, frozen headers, units in headers, Spanish headers. | openpyxl (existing dependency) |
| **PDF report** (Spanish, Atlas template) | US Letter portrait (landscape only for map/chart pages); cover with ATLAS wordmark; revision table (Rev 0, Elaboró: Pablo Maqueda, Revisó/Aprobó blank); índice; sections: objeto, bases de diseño, alternativas, resultados, cumplimiento, sensibilidad, conclusión (auto-drafted text + user-editable "Conclusión" field), anexos (BOM, segmentos, observaciones); footer "n / N"; PDF bookmarks; `[Código de documento]` placeholder (never a generated code). Colors #FF661D / #D54500 / #FFA400, text #4F4F4F, banner gradient #F5C400→#FF661D, Montserrat, flat (no shadows). | **reportlab** (pure Python, no system libs on Nixpacks). Bundle Montserrat TTF (SIL OFL) in `backend/app/dc_study/assets/fonts/`. Charts drawn with `reportlab.graphics`. |
| **DXF** | Copy of the block geometry plus layers `PV_CB`, `PV_SB`, `PV_ITS` (box INSERT/points with attributes NAME, TYPE, N_STRINGS, I_DESIGN_A, MPPT, INPUT), `DC_N1`, `DC_N2`, `DC_N3` (polylines per circuit with XDATA/attribs: section, conductor, length), `DC_LABELS`. CRS = plant EPSG. Layer names are ASCII. Re-importable by the existing DXF importer. | ezdxf (existing) |
| **`.pvdes.json`** | Project with `dc_study` embedded; existing export endpoint | existing |

## 14. API (FastAPI router `backend/app/routers/dc_study.py`, prefix `/api`)

| Method & path | Body → Response | Notes |
|---|---|---|
| GET `/projects/{pid}/its-design/blocks/{bid}/dc-study` | → `DcStudy \| null` | |
| PUT `/projects/{pid}/its-design/blocks/{bid}/dc-study` | `DcStudy` → `DcStudy` | validates schema; autosave from UI (debounced 1 s, like existing) |
| POST `.../dc-study/init` | `{price_library_id?, region?, template_ids?}` → `DcStudy` | prefill from block catalog, seed templates, conductor table |
| POST `.../dc-study/lint` | – → `LintItem[]` | fast (< 300 ms) |
| POST `.../dc-study/fix` | `{code, asset_ids?}` → `{block, lint}` | auto-fixes (orphans, duplicates, names) |
| POST `.../dc-study/energy/pvsyst` | multipart file → `EnergyProfile` | CSV/XLSX parse |
| POST `.../dc-study/alternatives` | `{template_id, name?}` → `Alternative` | also `PATCH/DELETE .../alternatives/{aid}`, `POST .../alternatives/{aid}/clone` |
| POST `.../dc-study/alternatives/{aid}/manual-segments/parse` | xlsx → preview + errors | same pattern as connections parse/import |
| POST `.../dc-study/run` | `{alternative_ids?: string[]}` → `AlternativeResult[]` | synchronous evaluation; 422 with lint if ECON_MISSING etc. |
| POST `.../dc-study/optimize` | `{alternative_ids, seed?, extra_boxes?, max_iter?, budget_s?}` → `{job_id}` | background |
| GET `/jobs/{job_id}` | → `{status, progress_pct, message, result?: AlternativeResult[]}` | |
| POST `.../dc-study/sensitivity` | `{params?: SensitivityParam[]}` → `SensitivityResult` | |
| POST `.../dc-study/alternatives/{aid}/apply` | – → `{block, validation}` | writes `parent_of`, box items/positions to the block; tracker geometry is locked |
| GET `.../dc-study/export/xlsx` · `/export/pdf` · `/export/dxf` | → file | filenames ASCII + RFC 5987 `filename*` |
| GET/POST/PUT/DELETE `/price-libraries[/{lid}]` | `PriceLibrary` | global; `POST /price-libraries/{lid}/import` (xlsx), `GET .../export` |
| GET/POST `/ampacity-tables[/{tid}]` | `AmpacityTable` | xlsx template import |

All endpoints respect the existing identity headers and project ownership rules in `identity.py`.

## 15. Code layout (where to put things)

```
backend/app/dc_study/
  __init__.py
  models.py          # Pydantic mirrors of schemas/types.ts
  seed/alternative_templates.json, conductors_iec60228.json
  engine.py          # 9.1–9.11 pure functions (no I/O)
  segments.py        # geometry → segments (uses its_connections / its_optimize helpers)
  bom.py             # quantities + price resolution
  energy.py          # PVsyst parser, H_eq
  economics.py       # NPV
  lint.py            # catalogue §11
  optimize.py        # §10 (wraps its_optimize.locate_and_assign)
  sensitivity.py
  export_xlsx.py, export_pdf.py, export_dxf.py
  assets/fonts/Montserrat-*.ttf, assets/atlas_wordmark.svg|png (ask Pablo for the official file)
  price_store.py     # global libraries under PVDES_DATA_DIR/price_libraries
backend/app/routers/dc_study.py, routers/price_libraries.py
backend/tests/dc_study/test_*.py + fixtures/mendizabal/ (copy of this package's fixtures)
frontend/src/types/dcStudy.ts           # = schemas/types.ts
frontend/src/pages/DcStudyPage.tsx      # wizard shell + routes
frontend/src/components/dcstudy/{ImportStep,EquipmentStep,AlternativesStep,RunStep,CompareStep,LintDrawer,PriceLibraryTable,ProvenanceChip}.tsx
frontend/src/components/dcstudy/charts/{Scatter,StackedBar,Tornado}.tsx
frontend/src/lib/i18n.ts                # minimal ES/EN dictionary, default "es"
```
Register routers in `main.py`. Add the nav tab in `AppShell.tsx` and the route in `App.tsx` under `/its/:id` (`dc-study/:step?`). Add `reportlab` to `backend/requirements.txt`.

## 16. Performance targets (4 GB Hostinger VPS, single worker)

| Operation | Target (p95) |
|---|---|
| Lint, 600 strings | < 300 ms |
| Evaluate 1 alternative (geometry, 600 strings, 80 boxes) | < 1 s; 9 alternatives < 5 s |
| PVsyst 8,760-row parse | < 2 s (XLSX), < 0.5 s (CSV) |
| Optimize 1 combiner alternative (600 strings, 3 types × 6 k) | < 20 s; 2,000-string block < 90 s |
| Sensitivity (8 params × 2 × 9 alts, BOM fixed) | < 2 s |
| xlsx export < 3 s; PDF < 10 s; DXF < 3 s | |
| Frontend: step switch < 200 ms; canvas with 600 strings 60 fps pan/zoom (existing canvas) | |
| Memory per optimize job < 300 MB | |

## 17. Acceptance tests (Mendizábal fixtures)

Fixtures are in `fixtures/mendizabal/` (rebuild with `tools/build_fixtures.py` from the original study files). Expected numbers live in **`fixtures/mendizabal/expected_values.json`** (58 entries, each with formula, source and tolerance). Tests must load values from that file rather than hard-coding them.

### 17.1 Unit (engine), pytest `backend/tests/dc_study/test_engine.py`
| Test id | Input | Expected (source) |
|---|---|---|
| AT-01 block KPIs | `pvdes/pvdesign_input_OPTIMO_06_BloqueTipo.pvdes.json` | strings 598, trackers 154 (142×4 + 6×3 + 6×2), dc_kwp 10,967.32, DC/AC 1.2463 @ 8,800 kVA (DXF + computed) |
| AT-02 study KPIs | 592 strings | 10,857.28 kWp, DC/AC 1.2338 |
| AT-03 Voc memoria | β −0.20 %/°C, T 2 °C | 1,459.1 V (= memoria cell L6 1,459.1282) |
| AT-04 Voc at TMY min | β −0.25 %/°C, T −1.8 °C | 1,488.4 V ≤ 1,500 ✓ |
| AT-05 T_min allowable | β −0.25 / −0.23 / −0.20 %/°C | −5.1 / −7.7 / −12.6 °C |
| AT-06 Vmp hot | T_cell 70 °C, β_Vmp −0.25/−0.30/−0.35 %/°C | 1,020.8 / 995.0 / 969.1 V ≥ 905 V start ✓ (β_Vmp assumed, not in files) |
| AT-07 box currents | Isc 16.62 × 1.1 × n | 12 → 219.4 A, 16 → 292.5 A (× 1.25 = 365.6 A), 18 → 329.1 A |
| AT-08 MPPT current | 5 × CB16 = 80 strings, Imp × 1.1 | 1,402.7 A vs 1,435 A → pass, margin 2.25 %, warn (< 3 %) |
| AT-09 R at 70 °C | Al 500 mm², R20 0.0605 | 0.07269 Ω/km |
| AT-10 Nivel 2 ΔV | L = 475.4 / 508.4 / 541.4 m; 16 and 12 strings | 1.53/1.15, 1.64/1.23, **1.75/1.31 %** (17.6/13.2, 18.9/14.1, 20.1/15.1 V) |
| AT-11 H_eq | `pvsyst_hourly_MEN.csv`, P_nom 459,681 kWp | 1,339.12 h (±0.5); PVsyst ohmic 1.5002 %; T_amb min −1.8 °C; TArray max 64.274 °C |
| AT-12 NPV formula | synthetic: E = 100 MWh, c = 50, r = 8 %, e = 0, d = 0, N = 1 | 4,629.63 (= 5,000/1.08) |
| AT-13 BOM roll-up | synthetic 2 segments + 1 box with known prices | exact sums; `PRICE_OTHER_REGION` raised when only BR exists |
| AT-14 determinism | run twice | identical `AlternativeResult` JSON (minus run_id/timestamps), same `inputs_hash` |

### 17.2 Lint, `test_lint.py`
| Test id | Input | Expected |
|---|---|---|
| AT-20 | OPTIMO pvdes | ORPHAN_STRINGS = 6 strings on trackers MEN-T006 and MEN-T154 (fail) |
| AT-21 | raw DXF `06_BloqueTipo/2.2_PV MX MENDIZABAL Bloque Tipo BT.dxf` (37.6 MB, **not in repo**: optional test, skip if absent) | DUPLICATE_BOX = 2 |
| AT-22 | template OP2.2a with 50 boxes, 40 inputs, paralleling none | BOXES_GT_INPUTS fail; with `sb_merge` 2/input → pass |
| AT-23 | price library seed, region MX | 12 estimated rows (Al solar 6/10/16 mm² + HDPE 3", ×3 regions); any BOM using them → PRICE_ESTIMATED |
| AT-24 | project name "MEN Bloque Tipo ÓPTIMO" | NON_ASCII_NAME warn; export filename ASCII `MEN_Bloque_Tipo_OPTIMO.pvdes.json` + `filename*=UTF-8''…` (M0-1 regression) |
| AT-25 | dc_study_seed (energy from PVsyst) | PVSYST_INCONSISTENT lists 630 W, 1.17, 5.1 m, plant scope |
| AT-26 | seed with T_min basis average 2.21 °C | TMIN_NOT_EXTREME warn |
| AT-27 | seed economics null | POST /run → 422, ECON_MISSING |
| AT-28 | 10.771 MWp at 18.34 kWp/string | NON_INTEGER_STRINGS (587.3) |

### 17.3 Integration / E2E
| Test id | Flow | Expected |
|---|---|---|
| AT-40 | Import OPTIMO pvdes → init study → fill economics (test values) → run `OPT_DXF` | result has 40 CB-level boxes (26 CB + 14 C&SB), 26 SB, 1 ITS. Compliance includes VOC_MAX, MPPT_CURRENT, VD_PATH. Lint has ORPHAN_STRINGS |
| AT-41 | Auto-fix orphans → re-run | 598 strings assigned, no box exceeds 16 inputs |
| AT-42 | Optimize `OP2.2`-type on OPTIMO geometry, seed 1, twice | identical assignment and TCO; TCO(opt) ≤ TCO(evaluated original) |
| AT-43 | Load 8 study templates as manual_table with study aggregate lengths (from `parameters.json` → `study_alternatives`) | all 8 evaluate. CAPEX differs from study `cost_usd_row8` (reference only, **not asserted**); the report shows both columns |
| AT-44 | Export xlsx | opens in openpyxl and LibreOffice headless without errors; no formula contains XLOOKUP; no header contains "USD/MWp"; no cell contains the forbidden Level-2 synonym (grep test on all strings) |
| AT-45 | Export PDF | US Letter; page 1 cover; bookmarks present; footer "n / N" on every page; contains "[Código de documento]"; fonts embedded = Montserrat |
| AT-46 | Export DXF → re-import via existing DXF importer | same box count and assignments |
| AT-47 | Old `.pvdes.json` without `dc_study` | loads and saves unchanged (round-trip equality except `updated_at`) |

**Fixture TBD (not derivable from files; tests marked `xfail` until provided):** extreme record min temperature for Mendizábal; datasheet β_Voc / β_Vmp / max series fuse; box rated currents; energy price, discount rate, life, escalation, degradation; Atlas voltage-drop limits; ampacity tables; per-alternative segment tables for OP1–OP3.2 (the study gives aggregates only); a block-level PVsyst run matching 655 W / 1.246 / 5.2 m.

## 18. Milestones

| Milestone | Scope | Exit criteria |
|---|---|---|
| **M0 – Fixes (½ day)** | M0-1: `.pvdes.json` export filename. Use an ASCII fallback (`unicodedata` NFKD transliteration) plus `filename*=UTF-8''<percent-encoded>` in `routers/projects.py::export_project`. Apply the same helper to all new exports. M0-2: add `dc_study` optional field (Py + TS) with round-trip test. | AT-24, AT-47 |
| **M1 – MVP core** | Data model, global price library (CRUD + xlsx import/export + seed), conductor table, templates, Step 1–3 UI, engine 9.1–9.11 (method A energy), manual_table + geometry segments for combiner, lint catalogue, Step 4 "Calcular todo", Step 5 ranking table + CAPEX stacked bar + scatter, xlsx export, `.pvdes.json` | AT-01…AT-14, AT-20, AT-22…AT-28, AT-40, AT-41, AT-43, AT-44, AT-47 |
| **M2 – MVP optimizer** | TCO optimizer for combiner (§10 steps 1–6), background jobs, Pareto, "Aplicar al bloque", tornado + break-even ratio | AT-42 + performance targets §16 |
| **v1.1 – Reports** | PDF (Atlas template), DXF export with assignments, ampacity table import + AMPACITY check active | AT-45, AT-46 |
| **v2** | Harness-bus geometric optimizer (DP per row), hourly method B with R(T), `from_load` conductor temperature, trench/messenger corridor detection, multi-block roll-up (×N blocks with per-block lengths), PVsyst DC-loss write-back file, price-library sharing across teams, optional MILP check (OR-Tools) for small instances | – |

**MVP definition = M0 + M1 + M2.** A user can load Pablo's DXF block and the 8 study schemes, fill the missing equipment and economic data, get a like-for-like ranking with compliance and lint, optimize combiner grouping for TCO, see sensitivity, and export xlsx + `.pvdes.json`.

## 19. Open questions for Pablo

1. **Design T_min**: which extreme minimum to use for Mendizábal (record / ASHRAE extreme annual / other) and its value. Files only have the 2 °C / 2.21 °C averages and the TMY −1.8 °C. With β_Voc −0.25 %/°C, 28 modules reach 1,500 V at −5.1 °C.
2. **Module datasheet**: exact model, β_Voc (memoria says −0.20 %/°C; DB modules −0.23/−0.25), β_Vmp or γ_Pmp, max series fuse, bifaciality. Is the 1.1 current factor still the Atlas rule?
3. **Inverter**: confirm 1,435 A is the per-MPPT current limit with 5 inputs per MPPT (8 × 5 = 40), and the input fuse rating. Confirm the 8 × 1,100 kW arrangement.
4. **Boxes**: rated currents, real inputs of the C&SB, and whether paralleling 50–51 boxes onto 40 inputs (via SB merge or Y) is acceptable, and with what fuse/ampacity rule.
5. **Economics**: energy price (USD/MWh), escalation, discount rate, life, degradation to value losses.
6. **Prices**: which region and date to use as the MX baseline. Confirm the Al solar cable ("ESTIMADO") and Cu large-section prices (study typed Cu 500 mm² 139.55 vs COSTOS REF BR 59.09 USD/m incl. labour). Who owns library updates?
7. **Voltage-drop criteria** per level and string→ITS (Atlas / CFE requirement).
8. **Current rule**: IEC 62548 (1.25) or NOM-001-SEDE/NEC 690 (1.25 × 1.25) as the default. Which NOM-001-SEDE edition applies?
9. **Ampacity source**: will Atlas provide manufacturer tables, or transcribe IEC 60364-5-52 / NOM Tabla 310-15 for the import template?
10. **Quantity parameters**: cable slack %, termination tails, messenger bracket spacing, connectors and fuses per string, trench sharing rules.
11. **Geometry rules**: may the optimizer split one tracker's strings across two boxes? Must boxes sit at tracker ends or road edges only?
12. **EPSG**: confirm 32614 for Mendizábal.
13. **PVsyst**: can a block-level run with 655 W / DC/AC 1.246 / pitch 5.2 m be provided for H_eq?
14. **Report branding**: an official ATLAS wordmark file for the PDF, and the document-code convention (kept as the `[Código de documento]` placeholder until then).

## 20. Appendix

### 20.1 Mendizábal reference data (from files; full list in `fixtures/mendizabal/parameters.json`)
Module: 655 W, Vmp 41.08 V, Imp 15.94 A, Voc 49.82 V, Isc 16.62 A, αIsc +0.05 %/°C, βVoc −0.20 %/°C (memoria), bifacial current factor 1.1, string fuse 25 A, N0 4 mm² Cu XLPE 90 °C. Source: 2.2 memoria sheet "DC NIVEL (0,1,2) AL" row 6/11.
ITS SG8800UD-MV: 1,500 V, MPPT 895–1,500 V, start 905 V, 8 MPPT, 40 DC inputs, 1,435 A, Isc max 3,528 A, 8,800/9,064/10,120 kVA at 45/40/22.5 °C, AC 20–35 kV, PF 0.9. Source: memoria "BASE DE DATOS EQUIPOS PRINCIPAL" row 14.
DXF block: 154 trackers (142×4-str 134.168 m, 6×3-str 101.1 m, 6×2-str 68.13 m), width 2.382 m, pitch 5.2 m, GCR 0.458, area 10.864 ha, 26 CB + 14 C&SB + 26 SB + 1 ITS. Lengths: BT N1 70,204.6 m (one pole), Nivel 2 aerial 9,852.6 m + buried 3,670.3 m, N3 1,867.7 m. CB→SB runs 475.4 / 508.4 / 541.4 m.
Study reference (not to be reproduced exactly; see `expected_values.json` `study.*`): cost per ITS (comparison row 8) OP1 2,259,432; OP2.1 5,380,268; OP2.1a 1,272,037; OP2.2 1,214,264; OP2.2a 1,204,371; OP3.1 1,132,740; OP3.1a 1,427,213; OP3.2 4,835,096 USD. Memoria DC losses 1.03 / 1.57 / 1.95 / 2.33 / 1.81 / 1.95 / 1.57 / 1.95 %.

### 20.2 Glossary ES/EN
Bloque tipo = typical block · ITS = inverter/transformer station (skid) · CB = caja combinadora / combiner box · C&SB = combinadora con seccionamiento · SB = caja de seccionamiento / sectioning box · TB&SB = caja terminal y seccionamiento (harness-bus) · Arnés = harness · Cable continuo = continuous bus cable · Nivel 1/2/3 = Level 1/2/3 · Mensajero = messenger wire · Mano francesa = cantilever bracket · Hinca = driven post · Zanja = trench · MO (mano de obra) = labour · Memoria de cálculo = calculation report.

### 20.3 Source files (box)
Study copy: `/workspace/bloque_tipo/` (8 alternative folders, comparison workbook, `4_Analisis 28 módulos x strings/` with the PVsyst hourly XLSX). Pablo's DXF: `/workspace/bloque_tipo/06_BloqueTipo/2.2_PV MX MENDIZABAL Bloque Tipo BT.dxf`. Previous outputs: `/workspace/bloque_tipo_out/`. Repo snapshot used for this spec: `/workspace/bloque_tipo_work/pvDesign_repo` @ 388b71b.
