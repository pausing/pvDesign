"""Pydantic v2 mirror of frontend/src/types/dcStudy.ts."""

from __future__ import annotations

from typing import Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer

Region = Literal["MX", "CL", "BR", "OTHER"]
Conductor = Literal["Cu", "Al"]
Severity = Literal["info", "warn", "fail"]
CableLevel = Literal["N0", "N1", "N2", "N3"]
Installation = Literal["aerial_messenger", "clip_on_tracker", "buried_direct", "buried_conduit", "tray"]
PriceCategory = Literal[
    "cable",
    "box",
    "harness",
    "connector",
    "fuse",
    "support",
    "messenger",
    "trench",
    "conduit",
    "labor",
    "its",
    "other",
]
Archetype = Literal["combiner", "harness_bus"]
LengthSource = Literal["geometry", "manual_table"]
BoxKind = Literal["cb", "csb", "sb", "tb_sb"]
PriceUnit = Literal["m", "pcs", "set", "h"]


class Provenance(BaseModel):
    model_config = ConfigDict(extra="allow")
    source: Literal["datasheet", "study_file", "dxf", "pvsyst", "user", "default", "computed"]
    file: Optional[str] = None
    cell: Optional[str] = None
    note: Optional[str] = None
    quote_ref: Optional[str] = None
    supplier: Optional[str] = None


class PriceMatch(BaseModel):
    model_config = ConfigDict(extra="allow")
    conductor: Optional[Conductor] = None
    section_mm2: Optional[float] = None
    level: Optional[CableLevel] = None
    box_inputs: Optional[int] = None
    box_kind: Optional[BoxKind] = None
    harness_strings: Optional[int] = None
    trench_circuits: Optional[int] = None


class PriceItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    key: str
    category: PriceCategory = "other"
    description: str = ""
    unit: str = "m"
    region: Region = "MX"
    currency: str = "USD"
    material_per_unit: float = 0.0
    labor_per_unit: float = 0.0
    price_date: Optional[str] = None
    estimated: bool = False
    source: Provenance = Field(default_factory=lambda: Provenance(source="user"))
    match: Optional[PriceMatch] = None


class PriceLibrary(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    region_default: Region = "MX"
    currency: str = "USD"
    fx_to_usd: dict[str, float] = Field(default_factory=dict)
    fx_date: Optional[str] = None
    items: list[PriceItem] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""
    locked: bool = False


class ModuleElectrical(BaseModel):
    model_config = ConfigDict(extra="allow")
    spec_id: Optional[str] = None
    pmp_w: float
    vmp_v: float
    imp_a: float
    voc_v: float
    isc_a: float
    alpha_isc_per_c: float = 0.0005
    beta_voc_per_c: float = -0.002
    beta_vmp_per_c: Optional[float] = None
    gamma_pmp_per_c: Optional[float] = None
    noct_c: Optional[float] = None
    max_series_fuse_a: Optional[float] = None
    max_system_voltage_v: float = 1500
    bifacial: bool = True
    bifaciality_pu: Optional[float] = None
    bifacial_current_factor: float = 1.1
    provenance: dict[str, Provenance] = Field(default_factory=dict)


class RatedKva(BaseModel):
    temp_c: float
    kva: float


class InverterStationElectrical(BaseModel):
    model_config = ConfigDict(extra="allow")
    spec_id: Optional[str] = None
    model: str = ""
    vdc_max_v: float = 1500
    mppt_min_v: float = 895
    mppt_max_v: float = 1500
    start_v: Optional[float] = 905
    mppt_count: int = 8
    dc_inputs_total: int = 40
    dc_inputs_per_mppt: Optional[int] = 5
    imax_per_mppt_a: float = 1435
    isc_max_per_mppt_a: Optional[float] = None
    isc_max_station_a: Optional[float] = None
    input_fuse_a: Optional[float] = None
    s_rated_kva_by_temp: list[RatedKva] = Field(default_factory=list)
    ac_power_basis_temp_c: float = 45


class BoxType(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    kind: BoxKind
    inputs: int
    outputs: int = 1
    rated_current_a: Optional[float] = None
    rated_voltage_v: float = 1500
    string_fuse_a: Optional[float] = None
    output_fuse_a: Optional[float] = None
    price_key: Optional[str] = None


class AmpacityRef(BaseModel):
    basis: Literal["manufacturer", "iec_60364_5_52", "nom_001_sede_310", "user"]
    table_id: Optional[str] = None
    reference_method: Optional[str] = None
    base_ampacity_a: float
    reference_ambient_c: float
    reference_ground_c: Optional[float] = None


class AmpacityTableRow(BaseModel):
    conductor: Conductor
    insulation: str
    method: str
    section_mm2: float
    ampacity_a: float


class AmpacityTable(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name: str
    standard: str
    rows: list[AmpacityTableRow] = Field(default_factory=list)
    temp_correction: list[dict[str, Any]] = Field(default_factory=list)
    grouping_correction: list[dict[str, Any]] = Field(default_factory=list)
    soil_resistivity_correction: list[dict[str, Any]] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=lambda: Provenance(source="user"))


class CableType(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    level: CableLevel
    conductor: Conductor
    section_mm2: float
    conductor_class: Optional[int] = 2
    tinned: bool = False
    insulation: Literal["XLPE", "EPR", "PV_EN50618", "OTHER"] = "XLPE"
    max_conductor_temp_c: float = 90
    r20_ohm_per_km: float
    voltage_rating_dc_v: float = 1500
    ampacity: Optional[AmpacityRef] = None
    price_key: Optional[str] = None
    provenance: dict[str, Provenance] = Field(default_factory=dict)
    r20_verified: bool = False


class TminCandidate(BaseModel):
    basis: Literal["record_min", "ashrae_extreme_annual_min", "tmy_min", "average_min", "user"]
    value_c: float
    provenance: Provenance


class SiteConditions(BaseModel):
    model_config = ConfigDict(extra="allow")
    epsg: int = 32614
    epsg_confirmed: bool = False
    t_min_design_c: float = -1.8
    t_min_basis: Literal["record_min", "ashrae_extreme_annual_min", "tmy_min", "average_min", "user"] = "tmy_min"
    t_min_candidates: list[TminCandidate] = Field(default_factory=list)
    t_amb_max_c: float = 40.0
    t_cell_max_c: Optional[float] = None
    delta_t_cell_c: Optional[float] = None
    ground_temp_c: Optional[float] = None
    soil_thermal_resistivity_k_m_per_w: Optional[float] = None
    altitude_m: Optional[float] = None


class ConductorTempFixed(BaseModel):
    mode: Literal["fixed"] = "fixed"
    temp_c: float = 70


class ConductorTempFromLoad(BaseModel):
    mode: Literal["from_load"]
    ambient_c: float


class DesignRules(BaseModel):
    """Design and quantity parameters — open-question values live here as configurables."""

    model_config = ConfigDict(extra="allow")
    current_rule: Literal["IEC_62548", "NEC_690_NOM_690", "custom"] = "IEC_62548"
    current_factors: list[float] = Field(default_factory=lambda: [1.25])
    vd_current_basis: Literal["impp_stc", "impp_stc_x_bif"] = "impp_stc"
    vd_reference_voltage: Literal["vmp_string_stc"] = "vmp_string_stc"
    vd_max_pct_by_level: dict[str, float] = Field(default_factory=dict)
    vd_max_pct_path: Optional[float] = None
    conductor_temp_for_losses: Union[ConductorTempFixed, ConductorTempFromLoad] = Field(
        default_factory=ConductorTempFixed
    )
    allow_parallel_feeders_per_input: bool = False
    max_feeders_per_input: Optional[int] = None
    allow_split_tracker: bool = False
    cable_slack_pct: float = 0.0
    termination_tail_m: float = 0.0
    n0_length_m: Optional[float] = None
    connectors_per_string: Optional[float] = None
    fuses_per_string: Optional[float] = None
    pile_spacing_m: Optional[float] = None
    extra_posts_per_crossing: float = 0.0
    conduits_per_circuit: Optional[float] = None
    apply_isc_temp_uplift: bool = False
    mppt_warn_margin_pct: float = 3.0
    price_stale_days: int = 180
    fuse_min_x_isc: Optional[float] = 1.5
    fuse_max_x_isc: Optional[float] = 2.4
    nom_edition: Optional[str] = None


class LevelSpec(BaseModel):
    level: CableLevel
    enabled: bool = True
    conductor: Conductor
    allowed_sections_mm2: list[float] = Field(default_factory=list)
    installation: Installation = "aerial_messenger"
    tapered: bool = False


class Paralleling(BaseModel):
    mode: Literal["none", "sb_merge", "y_connector"] = "none"
    feeders_per_input: int = 1


class AlternativeTemplate(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    name_es: str
    name_en: str = ""
    archetype: Archetype
    its_orientation: Optional[Literal["N-S", "E-W"]] = None
    box_types_allowed: list[str] = Field(default_factory=list)
    max_strings_per_box: int = 16
    levels: list[LevelSpec] = Field(default_factory=list)
    paralleling: Optional[Paralleling] = None
    notes: Optional[str] = None
    source: Optional[Provenance] = None


class Segment(BaseModel):
    id: str
    level: CableLevel
    from_id: str = ""
    to_id: str = ""
    route_length_m: float
    poles: int = 2
    parallel: int = 1
    conductor: Conductor
    section_mm2: float
    installation: Installation = "aerial_messenger"
    strings_downstream: float
    trench_group_id: Optional[str] = None
    aggregate: bool = False
    worst_run: bool = False


class BoxPosition(BaseModel):
    id: str
    x: float
    y: float
    box_type_id: str


class Alternative(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    template_id: str
    name: str
    length_source: LengthSource = "manual_table"
    parent_of: dict[str, str] = Field(default_factory=dict)
    box_positions: list[BoxPosition] = Field(default_factory=list)
    box_to_input: dict[str, dict[str, int]] = Field(default_factory=dict)
    manual_segments: list[Segment] = Field(default_factory=list)
    overrides: dict[str, Any] = Field(default_factory=dict)
    locked: bool = False
    declared_boxes: Optional[int] = None
    declared_strings: Optional[int] = None


class Economics(BaseModel):
    energy_price_per_mwh: Optional[float] = None
    escalation_pct_per_year: Optional[float] = None
    discount_rate_pct: Optional[float] = None
    life_years: Optional[float] = None
    degradation_pct_per_year: Optional[float] = None
    contingency_pct: float = 0.0
    currency: str = "USD"


class PvsystMeta(BaseModel):
    model_config = ConfigDict(extra="allow")
    file: str = ""
    variant: str = ""
    pnom_dc_kwp: float = 0.0
    columns_used: dict[str, str] = Field(default_factory=dict)
    hourly: Optional[list[dict[str, Any]]] = None
    pvsyst_ohmic_loss_pct: Optional[float] = None
    inconsistencies: list[str] = Field(default_factory=list)
    t_amb_min_c: Optional[float] = None
    t_array_max_c: Optional[float] = None
    n_hours: Optional[int] = None


class EnergyProfile(BaseModel):
    method: Literal["loss_factor_hours", "hourly"] = "loss_factor_hours"
    source: Literal["pvsyst_hourly_csv", "user_heq"] = "user_heq"
    heq_h: float = 0.0
    full_load_hours_h: Optional[float] = None
    pvsyst: Optional[PvsystMeta] = None


class LintItem(BaseModel):
    code: str
    severity: Severity
    message_es: str
    message_en: str
    asset_ids: list[str] = Field(default_factory=list)
    fix_hint: Optional[str] = None
    auto_fixable: bool = False
    clause: Optional[str] = None
    verified: Optional[bool] = None


class ComplianceCheck(BaseModel):
    code: str
    label_es: str
    value: Optional[float] = None
    limit: Optional[float] = None
    unit: str = ""
    margin_pct: Optional[float] = None
    severity: Severity = "info"
    formula: str = ""
    clause: Optional[str] = None
    clause_verified: bool = False
    asset_ids: list[str] = Field(default_factory=list)


class BomLine(BaseModel):
    price_key: Optional[str] = None
    category: PriceCategory
    description: str
    level: Optional[CableLevel] = None
    unit: str = "m"
    quantity: float
    material_unit: float = 0.0
    labor_unit: float = 0.0
    total: float = 0.0
    estimated_price: bool = False
    region_used: Region = "MX"
    rule: str = ""


class SegmentResult(Segment):
    r_t_ohm_per_km: float = 0.0
    conductor_temp_c: float = 70.0
    i_vd_a: float = 0.0
    i_design_a: float = 0.0
    ampacity_a: Optional[float] = None
    dv_v: float = 0.0
    dv_pct: float = 0.0
    p_loss_stc_w: float = 0.0


class AlternativeResult(BaseModel):
    alternative_id: str
    run_id: str = ""
    inputs_hash: str = ""
    strings: int = 0
    dc_kwp: float = 0.0
    dc_ac: float = 0.0
    boxes_by_type: dict[str, int] = Field(default_factory=dict)
    feeders_per_input_max: float = 0.0
    capex_total: float = 0.0
    capex_per_wp: float = 0.0
    capex_by_category: dict[str, float] = Field(default_factory=dict)
    loss_stc_w: float = 0.0
    loss_stc_pct: float = 0.0
    loss_annual_mwh: float = 0.0
    loss_annual_pct: float = 0.0
    npv_losses: float = 0.0
    tco: float = 0.0
    vd_max_path_pct: float = 0.0
    compliance: list[ComplianceCheck] = Field(default_factory=list)
    bom: list[BomLine] = Field(default_factory=list)
    segments: list[SegmentResult] = Field(default_factory=list)
    lint: list[LintItem] = Field(default_factory=list)
    feasible: bool = True
    study_cost_usd_row8: Optional[float] = None


class SensitivityParam(BaseModel):
    key: Literal["cu_price", "al_price", "energy_price", "discount_rate", "heq", "labor", "t_min", "slack"]
    low: float
    high: float


class SensitivityResult(BaseModel):
    base_best_alternative_id: str = ""
    bars: list[dict[str, Any]] = Field(default_factory=list)
    breakeven_cu_al_price_ratio: Optional[float] = None
    feasibility_flips: list[dict[str, Any]] = Field(default_factory=list)


class DcStudy(BaseModel):
    model_config = ConfigDict(extra="allow")
    version: Literal[1] = 1
    name: str = "Estudio DC"
    price_library_id: str = ""
    price_snapshot: list[PriceItem] = Field(default_factory=list)
    region: Region = "MX"
    module: ModuleElectrical
    station: InverterStationElectrical
    box_types: list[BoxType] = Field(default_factory=list)
    cable_types: list[CableType] = Field(default_factory=list)
    ampacity_tables: list[AmpacityTable] = Field(default_factory=list)
    site: SiteConditions = Field(default_factory=SiteConditions)
    rules: DesignRules = Field(default_factory=DesignRules)
    economics: Economics = Field(default_factory=Economics)
    energy: EnergyProfile = Field(default_factory=EnergyProfile)
    alternatives: list[Alternative] = Field(default_factory=list)
    results: list[AlternativeResult] = Field(default_factory=list)
    sensitivity: Optional[dict[str, Any]] = None
    last_run_at: Optional[str] = None
    conclusion: Optional[str] = None


class DcStudyInitRequest(BaseModel):
    price_library_id: Optional[str] = None
    region: Optional[Region] = None
    template_ids: Optional[list[str]] = None


class DcStudyFixRequest(BaseModel):
    code: str
    asset_ids: list[str] = Field(default_factory=list)


class DcStudyRunRequest(BaseModel):
    alternative_ids: Optional[list[str]] = None


class AlternativeCreate(BaseModel):
    template_id: str
    name: Optional[str] = None
    length_source: Optional[LengthSource] = None


def omit_none_dc_study(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("dc_study") is None:
        data.pop("dc_study", None)
    return data
