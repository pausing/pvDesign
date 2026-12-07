# Estudio DC

Source specification for the typical-block DC cabling study (M0+M1 in this change).

- `SPEC.md` — product and technical specification
- `HANDOFF.md` — implementer brief
- `schemas/` — TypeScript types, JSON Schema, templates, IEC 60228 R20 seed (verify)
- `fixtures/mendizabal/` — subset of Mendizábal expected values and seed JSON

Acceptance numbers live in `backend/tests/dc_study/fixtures/mendizabal/expected_values.json`.
The Level 2 cable (box → SB/ITS) is always named **Nivel 2** / **Level 2**.
