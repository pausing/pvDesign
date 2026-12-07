/**
 * pvDesign — DC Block Study ("Estudio de cableado DC / Bloque tipo") data model.
 * Target file in repo: frontend/src/types/dcStudy.ts  (mirror in backend/app/dc_study/models.py as Pydantic v2).
 *
 * Conventions
 *  - All lengths in metres (m), sections in mm², currents in A, voltages in V, powers in W/kW as named,
 *    energies in kWh/MWh as named, temperatures in °C, resistances in Ω/km, money in the library currency.
 *  - Field suffixes carry the unit: _m, _mm2, _a, _v, _w, _kw, _kwp, _kwh, _mwh, _c, _ohm_per_km, _pct (0–100), _pu (0–1).
 *  - Cable levels: N0 = module/string jumper or harness tail, N1 = string cable to box OR continuous bus cable,
 *    N2 = "Nivel 2" (box → sectioning box or → ITS), N3 = sectioning box → ITS. The word for the N2 level is
 *    ALWAYS "Nivel 2" / "Level 2" in code, UI and exports.
 *  - Everything is optional-on-load for backward compatibility: an ItsPvBlock without dc_study must still load.
 */

/* ------------------------------------------------------------------ shared */

export type Region = "MX" | "CL" | "BR" | "OTHER";
export type Conductor = "Cu" | "Al";
export type Severity = "info" | "warn" | "fail";
export type CableLevel = "N0" | "N1" | "N2" | "N3";
export type Installation =
  | "aerial_messenger"      // suspended on steel messenger along tracker piles
  | "clip_on_tracker"       // fixed to the tracker structure / torque tube
  | "buried_direct"
  | "buried_conduit"
  | "tray";

/** Every user-entered or imported number can carry where it came from. */
export interface Provenance {
  source: "datasheet" | "study_file" | "dxf" | "pvsyst" | "user" | "default" | "computed";
  file?: string;          // file name only (no absolute paths in exports)
  cell?: string;          // e.g. "DC NIVEL (0,1,2) AL!E6"
  note?: string;
}

/* ------------------------------------------------------------------ price library (global, shared by projects) */

export type PriceCategory =
  | "cable" | "box" | "harness" | "connector" | "fuse" | "support" | "messenger"
  | "trench" | "conduit" | "labor" | "its" | "other";

export interface PriceItem {
  key: string;                       // stable id, e.g. "cable.al.500.n2" or "costos_ref_r25"
  category: PriceCategory;
  description: string;               // Spanish label shown in BOM
  unit: "m" | "pcs" | "set" | "h";
  region: Region;
  currency: string;                  // ISO 4217, e.g. "USD", "MXN"
  material_per_unit: number;
  labor_per_unit: number;            // "MO" in Atlas workbooks; 0 if included
  price_date: string | null;         // ISO date of the quote; null → lint PRICE_UNDATED
  estimated: boolean;                // true → shown with ⚠ and listed in report "Supuestos"
  source: Provenance & { quote_ref?: string; supplier?: string };
  /** Optional technical match keys so the engine can pick items automatically. */
  match?: {
    conductor?: Conductor;
    section_mm2?: number;
    level?: CableLevel;
    box_inputs?: number;             // string box size (12/16/18 …)
    box_kind?: "cb" | "csb" | "sb" | "tb_sb";
    harness_strings?: 1 | 2 | 3 | 4;
    trench_circuits?: number;
  };
}

export interface PriceLibrary {
  id: string;
  name: string;
  region_default: Region;
  currency: string;
  fx_to_usd?: Record<string, number>; // e.g. { "MXN": 0.0588 } — user-entered, dated
  fx_date?: string | null;
  items: PriceItem[];
  created_at: string;
  updated_at: string;
  locked?: boolean;                  // snapshot used by a published report; edits create a copy
}

/* ------------------------------------------------------------------ equipment & site */

export interface ModuleElectrical {
  spec_id?: string;                  // link to ItsAssetSpec (kind "module") when present
  pmp_w: number; vmp_v: number; imp_a: number; voc_v: number; isc_a: number;
  alpha_isc_per_c: number;           // e.g. +0.0005 (= +0.05 %/°C)
  beta_voc_per_c: number;            // e.g. −0.0025
  beta_vmp_per_c?: number | null;    // if null, use gamma_pmp_per_c as proxy (lint MODULE_VMP_COEF_PROXY)
  gamma_pmp_per_c?: number | null;
  noct_c?: number | null;
  max_series_fuse_a?: number | null;
  max_system_voltage_v: number;      // module rating (1500)
  bifacial: boolean;
  bifaciality_pu?: number | null;    // φ
  bifacial_current_factor: number;   // applied to Isc/Imp for design (study: 1.1). 1.0 for monofacial.
  provenance?: Record<string, Provenance>;
}

export interface InverterStationElectrical {
  spec_id?: string;
  model: string;
  vdc_max_v: number;
  mppt_min_v: number; mppt_max_v: number; start_v?: number | null;
  mppt_count: number;
  dc_inputs_total: number;
  dc_inputs_per_mppt?: number | null;          // default dc_inputs_total / mppt_count
  imax_per_mppt_a: number;                     // study: 1435 (CONFIRM meaning)
  isc_max_per_mppt_a?: number | null;
  isc_max_station_a?: number | null;           // study: 3528
  input_fuse_a?: number | null;
  s_rated_kva_by_temp: { temp_c: number; kva: number }[]; // [{45,8800},{40,9064},{22.5,10120}]
  ac_power_basis_temp_c: number;               // which row defines DC/AC (default 45)
}

export interface BoxType {
  id: string;
  kind: "cb" | "csb" | "sb" | "tb_sb";         // combiner, combiner+sectioning, sectioning, harness/bus terminal+sectioning
  inputs: number;                               // string inputs (cb/csb) or feeder inputs (sb)
  outputs: number;
  rated_current_a?: number | null;              // null → lint BOX_RATING_MISSING
  rated_voltage_v: number;
  string_fuse_a?: number | null;
  output_fuse_a?: number | null;
  price_key?: string;
}

export interface CableType {
  id: string;
  level: CableLevel;
  conductor: Conductor;
  section_mm2: number;
  conductor_class?: 2 | 5;                      // IEC 60228 class
  tinned?: boolean;
  insulation: "XLPE" | "EPR" | "PV_EN50618" | "OTHER";
  max_conductor_temp_c: number;                 // 90 (XLPE) / 120 (EN 50618) — from datasheet
  r20_ohm_per_km: number;                       // IEC 60228 max DC resistance at 20 °C (or datasheet)
  r20_verified?: boolean;                       // seed table is verify-only until checked against the standard
  voltage_rating_dc_v: number;                  // 1500
  ampacity?: AmpacityRef | null;                // null → lint AMPACITY_MISSING
  price_key?: string;
  provenance?: Record<string, Provenance>;
}

/** Ampacity is never invented: it is either a manufacturer value or a row of a user-loaded standard table. */
export interface AmpacityRef {
  basis: "manufacturer" | "iec_60364_5_52" | "nom_001_sede_310" | "user";
  table_id?: string;                            // id of an imported AmpacityTable
  reference_method?: string;                    // e.g. "D1", "E", "F" (IEC) — as in the source table
  base_ampacity_a: number;                      // at the table's reference conditions
  reference_ambient_c: number;
  reference_ground_c?: number | null;
}

export interface AmpacityTable {
  id: string;
  name: string;
  standard: string;                             // "IEC 60364-5-52:2009+A1" / "NOM-001-SEDE-2012 Tabla 310-15(b)(16)" / "Manufacturer X"
  rows: { conductor: Conductor; insulation: string; method: string; section_mm2: number; ampacity_a: number }[];
  temp_correction: { ambient_c: number; factor: number; insulation: string; medium: "air" | "ground" }[];
  grouping_correction: { circuits: number; arrangement: string; factor: number }[];
  soil_resistivity_correction?: { k_m_per_w: number; factor: number }[];
  provenance: Provenance;
}

export interface SiteConditions {
  epsg: number;
  epsg_confirmed?: boolean;
  t_min_design_c: number;                       // used for Voc_max
  t_min_basis: "record_min" | "ashrae_extreme_annual_min" | "tmy_min" | "average_min" | "user";
  t_min_candidates: { basis: SiteConditions["t_min_basis"]; value_c: number; provenance: Provenance }[];
  t_amb_max_c: number;
  t_cell_max_c?: number | null;                 // if null: from PVsyst TArray max, else T_amb_max + ΔT_cell
  delta_t_cell_c?: number | null;               // used only when t_cell_max_c and PVsyst are absent
  ground_temp_c?: number | null;
  soil_thermal_resistivity_k_m_per_w?: number | null;
  altitude_m?: number | null;
}

/* ------------------------------------------------------------------ design rules */

export interface DesignRules {
  current_rule: "IEC_62548" | "NEC_690_NOM_690" | "custom";
  /** Multipliers on Isc_bif for conductor/protection sizing. IEC default [1.25]; NEC/NOM default [1.25, 1.25]. */
  current_factors: number[];
  vd_current_basis: "impp_stc" | "impp_stc_x_bif";   // study uses impp_stc (255 A = 15.94 × 16)
  vd_reference_voltage: "vmp_string_stc";            // 28 × 41.08 = 1150.24 V
  vd_max_pct_by_level: Partial<Record<CableLevel, number>>;
  vd_max_pct_path: number | null;                    // string → ITS (Q7)
  n0_length_m?: number | null;
  connectors_per_string?: number | null;
  fuses_per_string?: number | null;
  pile_spacing_m?: number | null;
  extra_posts_per_crossing?: number;
  conduits_per_circuit?: number | null;
  apply_isc_temp_uplift?: boolean;
  mppt_warn_margin_pct?: number;
  price_stale_days?: number;
  fuse_min_x_isc?: number | null;
  fuse_max_x_isc?: number | null;
  nom_edition?: string | null;
  conductor_temp_for_losses: { mode: "fixed"; temp_c: number } | { mode: "from_load"; ambient_c: number };
  allow_parallel_feeders_per_input: boolean;         // false → boxes > inputs is FAIL
  max_feeders_per_input?: number | null;
  allow_split_tracker: boolean;                      // strings of one tracker may go to different boxes
  cable_slack_pct: number;                           // user value; 0 by default + lint SLACK_ZERO (info)
  termination_tail_m: number;                        // per cable end; 0 by default
}

/* ------------------------------------------------------------------ alternatives */

export type Archetype =
  | "combiner"        // string home-run (N1) → CB/C&SB → (N2 Nivel 2) → [SB] → (N3) → ITS
  | "harness_bus";    // string → harness (N0) → continuous bus cable (N1, tapered or single section) → TB&SB → (N3) → ITS

export interface LevelSpec {
  level: CableLevel;
  enabled: boolean;
  conductor: Conductor;
  allowed_sections_mm2: number[];           // optimizer picks among these; single value = fixed
  installation: Installation;
  /** For harness_bus N1: taper the bus section by cumulative current. */
  tapered?: boolean;
}

export interface AlternativeTemplate {
  id: string;                               // "OP1", "OP2.1", … "OPT_DXF"
  name_es: string; name_en: string;
  archetype: Archetype;
  its_orientation?: "N-S" | "E-W";
  box_types_allowed: string[];              // BoxType ids
  max_strings_per_box: number;
  levels: LevelSpec[];
  paralleling?: { mode: "none" | "sb_merge" | "y_connector"; feeders_per_input: number };
  notes?: string;
  source?: Provenance;                      // which study folder it reproduces
}

/** Lengths/segments can come from geometry (pvDesign block) or from a manual table (study memoria). */
export type LengthSource = "geometry" | "manual_table";

export interface Segment {
  id: string;
  level: CableLevel;
  from_id: string;                          // string/harness/box/sb id
  to_id: string;
  route_length_m: number;                   // one-way route length (Manhattan by default)
  poles: 2 | 1;                             // 2 = + and − separate conductors along the route (default)
  parallel: number;                         // conductors in parallel per pole (≥1)
  conductor: Conductor;
  section_mm2: number;
  installation: Installation;
  strings_downstream: number;               // strings whose current flows in this segment
  trench_group_id?: string | null;          // segments sharing a trench / messenger run
}

export interface Alternative {
  id: string;
  template_id: string;
  name: string;                             // ASCII-safe slug enforced on export (lint NON_ASCII_NAME)
  length_source: LengthSource;
  /** Snapshot of the grouping used (parent_of child→parent) when length_source = geometry. */
  parent_of?: Record<string, string>;
  box_positions?: { id: string; x: number; y: number; box_type_id: string }[];
  box_to_input?: Record<string, { mppt: number; input: number }>;
  manual_segments?: Segment[];              // when length_source = manual_table (study reproduction)
  overrides?: Partial<DesignRules> & { price_overrides?: Record<string, number> };
  locked?: boolean;                         // user edited — optimizer must not overwrite
  declared_boxes?: number | null;
  declared_strings?: number | null;
}

/* ------------------------------------------------------------------ economics & energy */

export interface Economics {
  energy_price_per_mwh: number | null;      // Q5 — configurable; null → ECON_MISSING
  escalation_pct_per_year: number | null;
  discount_rate_pct: number | null;
  life_years: number | null;
  degradation_pct_per_year: number | null;  // losses scale with (1−d)^(2(y−1)) because I²
  contingency_pct: number;
  currency: string;
}

export interface EnergyProfile {
  method: "loss_factor_hours" | "hourly";
  source: "pvsyst_hourly_csv" | "user_heq";
  /** Σ_h (P_h / P_dc_nom)²  [h]. Mendizábal PVsyst file → 1339.12 h (plant-level run, see fixtures). */
  heq_h: number;
  full_load_hours_h?: number;
  pvsyst?: {
    file: string; variant: string; pnom_dc_kwp: number;
    columns_used: { time: string; p_kw: "EArray"; t_amb: "T_Amb"; t_array?: "TArray"; ohm?: "OhmLoss" };
    hourly?: { t: string; p_pu: number; t_amb_c: number; t_array_c?: number }[]; // stored only for method "hourly"
    pvsyst_ohmic_loss_pct?: number;          // PVsyst's own input, for comparison/write-back
    inconsistencies: string[];
  };
}

/* ------------------------------------------------------------------ results */

export interface ComplianceCheck {
  code: string;                    // e.g. "VOC_MAX", "VMP_MIN_MPPT", "BOX_CURRENT", "MPPT_CURRENT", "AMPACITY", "VD_PATH", "INPUTS"
  label_es: string;
  value: number | null; limit: number | null; unit: string;
  margin_pct: number | null;       // (limit − value)/limit × 100, sign so that negative = violation
  severity: Severity;
  formula: string;                 // human-readable, with numbers substituted
  clause?: string;                 // standard clause or "TBD"
  clause_verified?: boolean;
  asset_ids?: string[];
}

export interface BomLine {
  price_key: string | null;        // null → lint PRICE_MISSING
  category: PriceCategory;
  description: string;
  level?: CableLevel;
  unit: "m" | "pcs" | "set" | "h";
  quantity: number;
  material_unit: number; labor_unit: number;
  total: number;
  estimated_price: boolean;
  region_used: Region;
  rule: string;                    // how the quantity was computed
}

export interface SegmentResult extends Segment {
  r_t_ohm_per_km: number; conductor_temp_c: number;
  i_vd_a: number; i_design_a: number; ampacity_a: number | null;
  dv_v: number; dv_pct: number; p_loss_stc_w: number;
}

export interface AlternativeResult {
  alternative_id: string;
  run_id: string;
  inputs_hash: string;             // sha256 of canonical JSON of inputs (determinism check)
  strings: number; dc_kwp: number; dc_ac: number;
  boxes_by_type: Record<string, number>;
  feeders_per_input_max: number;
  capex_total: number; capex_per_wp: number;       // per Wp, NOT per MWp (lint label fixed)
  capex_by_category: Record<PriceCategory, number>;
  loss_stc_w: number; loss_stc_pct: number;
  loss_annual_mwh: number; loss_annual_pct: number;
  npv_losses: number; tco: number;                 // tco = capex_total + npv_losses
  vd_max_path_pct: number;
  compliance: ComplianceCheck[];
  bom: BomLine[];
  segments: SegmentResult[];
  lint: LintItem[];
  feasible: boolean;               // no "fail" compliance/lint
}

export interface LintItem {
  code: string; severity: Severity; message_es: string; message_en: string;
  asset_ids?: string[]; fix_hint?: string; auto_fixable?: boolean;
  clause?: string; verified?: boolean | null;
}

export interface SensitivityParam {
  key: "cu_price" | "al_price" | "energy_price" | "discount_rate" | "heq" | "labor" | "t_min" | "slack";
  low: number; high: number;       // relative (e.g. −0.3/+0.3) for prices, absolute for t_min (°C)
}

export interface SensitivityResult {
  base_best_alternative_id: string;
  bars: { key: string; alt_id: string; tco_low: number; tco_high: number; best_low: string; best_high: string }[];
  breakeven_cu_al_price_ratio?: number | null;
  feasibility_flips: { key: string; value: number; alt_id: string; check: string }[];
}

export interface DcStudy {
  version: 1;
  name: string;
  price_library_id: string;
  price_snapshot?: PriceItem[];    // copied at run time → reproducible reports
  region: Region;
  module: ModuleElectrical;
  station: InverterStationElectrical;
  box_types: BoxType[];
  cable_types: CableType[];
  ampacity_tables?: AmpacityTable[];
  site: SiteConditions;
  rules: DesignRules;
  economics: Economics;
  energy: EnergyProfile;
  alternatives: Alternative[];
  results?: AlternativeResult[];
  sensitivity?: { params: SensitivityParam[]; result?: SensitivityResult };
  last_run_at?: string | null;
}

/** Repo change: ItsPvBlock gains `dc_study?: DcStudy | null` (backend models.py ItsPvBlock + ItsBlockPatch). */
export interface ItsPvBlockDcStudyExtension { dc_study?: DcStudy | null }
