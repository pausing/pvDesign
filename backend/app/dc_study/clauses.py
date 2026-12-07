"""Standard clause references. Numbers are data, flagged verify — not legal text."""

from __future__ import annotations

from typing import TypedDict


class ClauseRef(TypedDict):
    id: str
    standard: str
    clause: str
    topic: str
    verified: bool
    note: str


CLAUSES: list[ClauseRef] = [
    {
        "id": "voc_iec_62548",
        "standard": "IEC 62548",
        "clause": "TBD",
        "topic": "VOC_MAX",
        "verified": False,
        "note": "Max PV array voltage corrected for the lowest expected cell temperature — verify edition and clause.",
    },
    {
        "id": "voc_nec_690_7",
        "standard": "NEC 690.7(A) / NOM-001-SEDE Art. 690-7",
        "clause": "TBD",
        "topic": "VOC_MAX",
        "verified": False,
        "note": "Verify clause numbers against the editions Atlas uses.",
    },
    {
        "id": "current_iec_62548",
        "standard": "IEC 62548",
        "clause": "TBD",
        "topic": "current_factors",
        "verified": False,
        "note": "Default factor [1.25] — verify against edition.",
    },
    {
        "id": "current_nec_690_8",
        "standard": "NEC 690.8(A)(1) / 690.8(B) / NOM-001-SEDE 690-8",
        "clause": "TBD",
        "topic": "current_factors",
        "verified": False,
        "note": "NEC/NOM style [1.25, 1.25] — edition and numbering TBD.",
    },
    {
        "id": "fuse_iec_62548",
        "standard": "IEC 62548",
        "clause": "TBD",
        "topic": "FUSE_RANGE",
        "verified": False,
        "note": "Commonly quoted 1.5·Isc ≤ In ≤ 2.4·Isc — verify.",
    },
    {
        "id": "ampacity_iec_60364",
        "standard": "IEC 60364-5-52 Annex B",
        "clause": "TBD (commonly Tables B.52.14–B.52.17, 2009)",
        "topic": "AMPACITY",
        "verified": False,
        "note": "Verify table numbers against the edition used. App ships no ampacity values.",
    },
    {
        "id": "ampacity_nom_310",
        "standard": "NOM-001-SEDE Art. 310-15",
        "clause": "TBD",
        "topic": "AMPACITY",
        "verified": False,
        "note": "Edition (2012 or later) and table numbering TBD.",
    },
    {
        "id": "iec_60228_r20",
        "standard": "IEC 60228",
        "clause": "Tables 1–3 (class 2 / class 5)",
        "topic": "R20",
        "verified": False,
        "note": "Seed R20 values must be verified against the standard before release (manual gate).",
    },
]


def clause_for(topic: str) -> str:
    hits = [c for c in CLAUSES if c["topic"] == topic]
    if not hits:
        return "TBD (verify)"
    parts = []
    for c in hits:
        flag = "verify" if not c["verified"] else "verified"
        parts.append(f"{c['standard']} {c['clause']} [{flag}]")
    return "; ".join(parts)
