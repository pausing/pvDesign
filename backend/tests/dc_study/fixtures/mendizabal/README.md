# Mendizábal fixtures

Everything here comes from Pablo's "Bloque Tipo" study folder and his 06_BloqueTipo DXF (box copies under `/workspace/bloque_tipo/`). Rebuild the JSON with `python3 tools/build_fixtures.py`.

- `pvdes/pvdesign_input_OPTIMO_06_BloqueTipo.pvdes.json`: Pablo's block with real geometry (154 trackers, 598 strings, 40 CB-level boxes, 26 SB, 1 ITS, EPSG 32614 inferred, 6 orphan strings).
- `pvdes/pvdesign_input_OP*.pvdes.json`: the 8 study options without geometry (grid placeholder, 592 strings, no grouping).
- `price_library.json`: `price_library` (COSTOS REF, MX/CL/BR, `estimated` flags) + `study_prices_as_used` (`Bloques Tipo!G`: typed cable prices + XLOOKUP to the Brazil base).
- `pvsyst_hourly_MEN.csv`: plant-level PVsyst run (variant: 630 Wp, ratio 1.17, pitch 5.1 m, 459.681 MWp). Use it as a normalized profile only.
- `expected_values.json`: acceptance values. `study.*` entries are reference-only (not asserted). `fixture_tbd.*` entries need Pablo.
- `dc_study_seed.json`: validates against `schemas/dc_study.schema.json`. Economics are null, so a run must return 422 ECON_MISSING.
- The raw 37.6 MB DXF (for the duplicate-box test) is not included: `/workspace/bloque_tipo/06_BloqueTipo/2.2_PV MX MENDIZABAL Bloque Tipo BT.dxf`.
- `Bloque_Tipo_MEN_parametros_pvDesign.xlsx` is the earlier extraction workbook. Its "Archivo fuente" column quotes original study file names verbatim.
