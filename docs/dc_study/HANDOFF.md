# HANDOFF — DC Block Study module for pvDesign

**To:** programmer agent (owner of `pausing/pvDesign`)
**From:** Pablo Maqueda's assistant, for Pablo Maqueda (Technical Director, Atlas Renewable Energy)
**Date:** 2026-12-06

## What to build
Build a new **"Estudio DC" (DC Block Study)** module inside ITS Design. It takes one typical PV block (one inverter station with ~600 strings) and compares DC cabling alternatives (Cu/Al string cable, 12/16/18-string boxes, Nivel 2 Cu/Al, continuous cable + harnesses, sectioning boxes, aerial messenger vs buried) on CAPEX, DC losses (STC %, MWh/yr, NPV) and compliance. It can also auto-group strings into boxes to minimize CAPEX + NPV(losses). The full spec is in `SPEC.md`, which is self-contained.

## Repo and where code goes
- Repo: `pausing/pvDesign`, branch from `main` (spec written against `388b71b`, 2026-12-05). Live at `https://portal.powerlearn.us/pv` (base path `/pv`, FastAPI serves the Vite build on :8000).
- Backend: new package `backend/app/dc_study/` (models, engine, segments, bom, energy, economics, lint, optimize, sensitivity, exports, price_store) and routers `backend/app/routers/dc_study.py` and `price_libraries.py`, registered in `main.py`. Global data goes in `PVDES_DATA_DIR/price_libraries/` and `PVDES_DATA_DIR/ampacity_tables/`.
- Model change: `ItsPvBlock.dc_study: Optional[DcStudy] = None` (+ `ItsBlockPatch`). Mirror the types in `frontend/src/types/dcStudy.ts`, copied from `schemas/types.ts`.
- Frontend: `frontend/src/pages/DcStudyPage.tsx`, `frontend/src/components/dcstudy/**`, route `/its/:id/dc-study/:step?` in `App.tsx`, nav tab "Estudio DC" in `AppShell.tsx`, and a minimal `lib/i18n.ts` (ES default, EN toggle). Charts are hand-written SVG (no new chart dependency).
- Reuse, don't duplicate: DXF import (`dxf_import.py`), `parent_of`, Manhattan lengths (`its_connections.py`), the capacitated p-median optimizer (`its_optimize.locate_and_assign`, `lock_tracker_geometry`), the validation levels `info/warn/fail`, and the openpyxl Excel round-trip pattern.
- New dependency: `reportlab` (PDF, v1.1). Bundle the Montserrat TTFs (OFL). Ask Pablo for the official ATLAS wordmark.
- Seed files to ship: `schemas/alternative_templates.json`, `schemas/conductors_iec60228.json` → `backend/app/dc_study/seed/`.
- Test fixtures: copy `fixtures/mendizabal/` → `backend/tests/dc_study/fixtures/mendizabal/`. Tests read expected numbers from `expected_values.json` (58 entries with formula, source and tolerance); don't hard-code them.

## MVP = M0 + M1 + M2 (SPEC §18)
1. **M0**: fix the `.pvdes.json` export filename for non-ASCII names (ASCII fallback + RFC 5987 `filename*`), and add the optional `dc_study` field with a backward-compatible round-trip.
2. **M1**: price library (global CRUD, xlsx import/export, seeded with 195 Mendizábal rows), equipment/site/rules/economics/energy (PVsyst hourly → H_eq), the 9 templates, alternatives with `geometry` or `manual_table` lengths, the engine (§9: Voc at extreme T_min, Vmp vs MPPT, currents, R(T), ΔV, I²R, H_eq energy, NPV, BOM/CAPEX), the lint catalogue (§11), the ranking table + scatter + stacked bar, xlsx export, `.pvdes.json`.
3. **M2**: TCO optimizer for the combiner archetype (§10, deterministic, background job, Pareto, "Aplicar al bloque"), tornado + Cu/Al break-even ratio.

v1.1 adds the PDF report (Atlas template, Spanish), DXF export and ampacity tables. v2 adds the harness-bus geometric optimizer, the hourly R(T) method, multi-block roll-up and the rest.

## Acceptance criteria (must pass for MVP)
- AT-01…AT-14 (engine), AT-20, AT-22…AT-28 (lint), AT-40…AT-44, AT-47 (integration). See SPEC §17. Highlights:
  - OPTIMO block: 598 strings, 154 trackers, 10,967.32 kWp, DC/AC 1.2463. 6 orphan strings flagged (MEN-T006, MEN-T154).
  - Voc 28 modules: 1,459.1 V (β −0.20 %/°C, 2 °C); 1,488.4 V (β −0.25 %/°C, −1.8 °C); T_min allowable −5.1 °C (β −0.25).
  - MPPT 1,402.7 A vs 1,435 A → pass, with a warn (margin 2.25 % < 3 %).
  - Nivel 2 Al 500 mm² ΔV at 541.4 m: **1.75 %** (16 strings) / **1.31 %** (12 strings); R70 0.07269 Ω/km.
  - H_eq from the PVsyst hourly fixture: 1,339.12 h.
  - Boxes > inputs without paralleling → fail (OP2.2a 50, OP2.1a/OP3.1a 51 vs 40).
  - Same inputs → byte-identical results (`inputs_hash`).
  - xlsx opens in plain Excel/LibreOffice: no XLOOKUP, no "USD/MWp" header, Spanish headers.
- Performance targets in SPEC §16 (evaluate 9 alternatives < 5 s; optimize 600 strings < 20 s per alternative on the 4 GB VPS).
- Old projects without `dc_study` load and save unchanged.

## House rules (strict)
- The box→SB/ITS cable level is **"Nivel 2" / "Level 2"** everywhere: code, UI, exports, DXF layers. The fixture builder (`tools/build_fixtures.py`) already renames source descriptions. Add a grep test so no other name for that level ever ships.
- **Never invent numbers.** Unknown engineering data stays `null` and raises lint. That covers box ratings, ampacity, β_Vmp, economics, extreme T_min and V-drop limits. The app ships **no** standard ampacity tables (they are copyrighted); the user imports them. The IEC 60228 R20 seed table must be verified against the standard before release (manual gate).
- Clause numbers for IEC 62548 / NEC 690 / NOM-001-SEDE / IEC 60364-5-52 are marked "verify" in the spec. Show them in the UI as references only, never as hard-coded legal text.
- Excel-compatible output only. Spanish technical documents. PDF: US Letter, Atlas colors (#FF661D, #D54500, #FFA400, text #4F4F4F, banner #F5C400→#FF661D), Montserrat, flat, cover, revision table (Elaboró: Pablo Maqueda), índice, "n / N" footer, bookmarks, `[Código de documento]` placeholder.
- Don't move trackers (geometry lock). Don't break the `/pv` base path or the `X-Powerlearn-*` identity headers.

## Open items (blocked on Pablo; implement with null + lint, tests `xfail`)
Extreme T_min, module datasheet coefficients, box ratings, per-MPPT limit meaning, economics (price, rate, life, escalation, degradation), MX price baseline and date, V-drop limits, current rule default, ampacity source, quantity parameters, tracker-split rule, EPSG 32614 confirmation, a block-level PVsyst run, ATLAS wordmark file. Full list in SPEC §19.

## Package contents
```
SPEC.md                       full spec
HANDOFF.md                    this brief
schemas/types.ts              TypeScript data model (authoritative units)
schemas/dc_study.schema.json  JSON Schema for ItsPvBlock.dc_study
schemas/price_library.schema.json
schemas/alternative_templates.json   8 study schemes + OPT_DXF + 7 box types (seed)
schemas/conductors_iec60228.json     R20 + α20 seed (verify)
fixtures/mendizabal/pvdes/*.pvdes.json     9 inputs (Pablo's DXF block + 8 study options)
fixtures/mendizabal/dxf/06_BloqueTipo_pvdesign_ready.dxf
fixtures/mendizabal/parameters.json        module, ITS, site, DXF facts, PVsyst summary, study results
fixtures/mendizabal/price_library.json     195 rows MX/CL/BR + prices the study actually used
fixtures/mendizabal/pvsyst_hourly_MEN.csv  8,760 h (GlobInc, T_Amb, TArray, EArray, OhmLoss)
fixtures/mendizabal/dc_study_seed.json     valid DcStudy draft (economics null on purpose)
fixtures/mendizabal/expected_values.json   58 acceptance values with formulas and sources
fixtures/mendizabal/Bloque_Tipo_MEN_parametros_pvDesign.xlsx  source-cell traceability (previous extraction)
tools/build_fixtures.py       rebuilds the JSON fixtures from the original study files
```
