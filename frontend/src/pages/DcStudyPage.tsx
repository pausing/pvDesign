import { useCallback, useEffect, useState } from "react";
import { NavLink, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { api, downloadBlob, downloadJson } from "../api/client";
import { CapexLossScatter } from "../components/dcstudy/charts/Scatter";
import { CapexStackedBar } from "../components/dcstudy/charts/StackedBar";
import { LintDrawer } from "../components/dcstudy/LintDrawer";
import { PriceLibraryTable } from "../components/dcstudy/PriceLibraryTable";
import { ItsConnectionCanvas } from "../components/ItsConnectionCanvas";
import { DxfImportDialog } from "../components/DxfImportDialog";
import { Button, Card, Field, NumInput, TextInput } from "../components/ui";
import { I18nContext, translate, type Lang, type Msg } from "../lib/i18n";
import type { AlternativeResult, DcStudy, LintItem } from "../types/dcStudy";
import type { ItsOutletContext } from "./ItsWorkspace";

const STEPS = ["import", "equipment", "alternatives", "run", "compare"] as const;
type Step = (typeof STEPS)[number];

function isStep(s: string | undefined): s is Step {
  return !!s && (STEPS as readonly string[]).includes(s);
}

export function DcStudyPage() {
  const { id, step: stepParam } = useParams();
  const navigate = useNavigate();
  const { block, updateBlock, project, replaceProject } = useOutletContext<ItsOutletContext>();
  const step: Step = isStep(stepParam) ? stepParam : "import";
  const [lang, setLang] = useState<Lang>("es");
  const t = useCallback((k: Msg) => translate(lang, k), [lang]);
  const [lint, setLint] = useState<LintItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [dxfOpen, setDxfOpen] = useState(false);
  const [eqTab, setEqTab] = useState("modulo");
  const study = block.dc_study ?? null;

  const persist = async (next: DcStudy) => {
    if (!id) return;
    const saved = await api.putDcStudy(id, block.id, next);
    updateBlock((b) => ({ ...b, dc_study: saved }));
  };

  const refreshLint = useCallback(async () => {
    if (!id || !block.dc_study) return;
    try {
      setLint(await api.lintDcStudy(id, block.id));
    } catch {
      setLint([]);
    }
  }, [id, block.id, block.dc_study]);

  useEffect(() => {
    void refreshLint();
  }, [refreshLint, step]);

  const go = (s: Step) => navigate(`/its/${id}/dc-study/${s}`);

  const results: AlternativeResult[] = study?.results ?? [];

  return (
    <I18nContext.Provider value={{ lang, t, setLang }}>
      <div className="flex h-full min-h-0 flex-col">
        <div className="flex shrink-0 items-center gap-2 border-b border-line px-4 py-2">
          <span className="text-[13px] font-medium">{t("estudioDc")}</span>
          <nav className="flex flex-wrap gap-1 text-[12px]">
            {STEPS.map((s, i) => (
              <NavLink
                key={s}
                to={`/its/${id}/dc-study/${s}`}
                className={({ isActive }) =>
                  `rounded-md px-2 py-1 ${isActive ? "bg-accent-dim text-accent" : "text-muted hover:text-text"}`
                }
              >
                {i + 1}. {t(s === "import" ? "importar" : s === "equipment" ? "equipos" : s === "alternatives" ? "alternativas" : s === "run" ? "calcular" : "comparar")}
              </NavLink>
            ))}
          </nav>
          <button type="button" className="ml-auto text-[12px] text-muted" onClick={() => setLang(lang === "es" ? "en" : "es")}>
            {lang === "es" ? "EN" : "ES"}
          </button>
        </div>
        <div className="flex min-h-0 flex-1">
          <div className="min-w-0 flex-1 overflow-auto p-4">
            {!study ? (
              <Card className="p-4">
                <p className="text-muted">No hay estudio en este bloque.</p>
                <Button
                  variant="primary"
                  className="mt-3"
                  disabled={busy}
                  onClick={() => {
                    if (!id) return;
                    setBusy(true);
                    void api
                      .initDcStudy(id, block.id)
                      .then((s) => updateBlock((b) => ({ ...b, dc_study: s })))
                      .finally(() => setBusy(false));
                  }}
                >
                  {t("init")}
                </Button>
              </Card>
            ) : null}

            {study && step === "import" ? (
              <div className="grid gap-4 lg:grid-cols-3">
                <div className="lg:col-span-2">
                  <div className="mb-2 text-[12px] text-muted">{t("bloqueActual")}: {block.name}</div>
                  <div className="h-[420px] overflow-hidden rounded-lg border border-line">
                    <ItsConnectionCanvas
                      block={block}
                      onChange={() => undefined}
                      onAutoAssign={() => undefined}
                      readOnly
                    />
                  </div>
                  <div className="mt-2 flex gap-2">
                    <Button variant="ghost" onClick={() => setDxfOpen(true)}>
                      DXF…
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        if (!id) return;
                        void api.fixDcStudy(id, block.id, "ORPHAN_STRINGS").then((r) => {
                          updateBlock(() => r.block);
                          setLint(r.lint);
                        });
                      }}
                    >
                      {t("corregirHuerfanos")}
                    </Button>
                  </div>
                </div>
                <Card className="space-y-1 p-3 text-[13px]">
                  <div>Trackers {block.geo_trackers?.length || block.items.filter((i) => i.kind === "table").length}</div>
                  <div>Strings {block.strings.length}</div>
                  <div>kWp {(((block.strings.length * 28 * (study.module.pmp_w || 655)) / 1000).toFixed(2))}</div>
                  <div>EPSG {study.site.epsg} {!study.site.epsg_confirmed ? "⚠" : ""}</div>
                </Card>
              </div>
            ) : null}

            {study && step === "equipment" ? (
              <div>
                <div className="mb-3 flex flex-wrap gap-1">
                  {(["modulo", "inversor", "cajas", "cables", "sitio", "reglas", "economia", "energia", "precios"] as const).map((tab) => (
                    <button
                      key={tab}
                      type="button"
                      className={`rounded-md px-2 py-1 text-[12px] ${eqTab === tab ? "bg-accent-dim text-accent" : "text-muted"}`}
                      onClick={() => setEqTab(tab)}
                    >
                      {t(tab)}
                    </button>
                  ))}
                </div>
                {eqTab === "modulo" ? (
                  <div className="grid max-w-xl grid-cols-2 gap-2">
                    <Field label="Pmp W"><NumInput value={study.module.pmp_w} onChange={(v) => void persist({ ...study, module: { ...study.module, pmp_w: v ?? 0 } })} /></Field>
                    <Field label="Vmp V"><NumInput value={study.module.vmp_v} onChange={(v) => void persist({ ...study, module: { ...study.module, vmp_v: v ?? 0 } })} /></Field>
                    <Field label="Imp A"><NumInput value={study.module.imp_a} onChange={(v) => void persist({ ...study, module: { ...study.module, imp_a: v ?? 0 } })} /></Field>
                    <Field label="Voc V"><NumInput value={study.module.voc_v} onChange={(v) => void persist({ ...study, module: { ...study.module, voc_v: v ?? 0 } })} /></Field>
                    <Field label="Isc A"><NumInput value={study.module.isc_a} onChange={(v) => void persist({ ...study, module: { ...study.module, isc_a: v ?? 0 } })} /></Field>
                    <Field label="β_Voc 1/°C"><NumInput value={study.module.beta_voc_per_c} onChange={(v) => void persist({ ...study, module: { ...study.module, beta_voc_per_c: v ?? 0 } })} /></Field>
                    <Field label="β_Vmp 1/°C"><NumInput value={study.module.beta_vmp_per_c ?? null} onChange={(v) => void persist({ ...study, module: { ...study.module, beta_vmp_per_c: v } })} /></Field>
                    <Field label="f_bif"><NumInput value={study.module.bifacial_current_factor} onChange={(v) => void persist({ ...study, module: { ...study.module, bifacial_current_factor: v ?? 1 } })} /></Field>
                  </div>
                ) : null}
                {eqTab === "inversor" ? (
                  <div className="grid max-w-xl grid-cols-2 gap-2">
                    <Field label="Modelo"><TextInput value={study.station.model} onChange={(v) => void persist({ ...study, station: { ...study.station, model: v } })} /></Field>
                    <Field label="I máx MPPT A"><NumInput value={study.station.imax_per_mppt_a} onChange={(v) => void persist({ ...study, station: { ...study.station, imax_per_mppt_a: v ?? 0 } })} /></Field>
                    <Field label="Entradas DC"><NumInput value={study.station.dc_inputs_total} onChange={(v) => void persist({ ...study, station: { ...study.station, dc_inputs_total: v ?? 0 } })} /></Field>
                    <Field label="MPPTs"><NumInput value={study.station.mppt_count} onChange={(v) => void persist({ ...study, station: { ...study.station, mppt_count: v ?? 0 } })} /></Field>
                  </div>
                ) : null}
                {eqTab === "sitio" ? (
                  <div className="grid max-w-xl grid-cols-2 gap-2">
                    <Field label="T mín °C"><NumInput value={study.site.t_min_design_c} onChange={(v) => void persist({ ...study, site: { ...study.site, t_min_design_c: v ?? 0 } })} /></Field>
                    <Field label="Base T mín">
                      <select
                        value={study.site.t_min_basis}
                        onChange={(e) => void persist({ ...study, site: { ...study.site, t_min_basis: e.target.value as DcStudy["site"]["t_min_basis"] } })}
                      >
                        <option value="record_min">Récord</option>
                        <option value="ashrae_extreme_annual_min">ASHRAE extrema</option>
                        <option value="tmy_min">TMY mín</option>
                        <option value="average_min">Promedio</option>
                        <option value="user">Usuario</option>
                      </select>
                    </Field>
                    <Field label="EPSG">
                      <NumInput
                        value={study.site.epsg}
                        onChange={(v) => void persist({ ...study, site: { ...study.site, epsg: v ?? 32614 } })}
                      />
                    </Field>
                    <label className="flex items-center gap-2 text-[12px] text-muted">
                      <input
                        type="checkbox"
                        checked={!!study.site.epsg_confirmed}
                        onChange={(e) => void persist({ ...study, site: { ...study.site, epsg_confirmed: e.target.checked } })}
                      />
                      EPSG confirmado
                    </label>
                  </div>
                ) : null}
                {eqTab === "reglas" ? (
                  <div className="grid max-w-xl grid-cols-2 gap-2">
                    <Field label="Regla de corriente">
                      <select
                        value={study.rules.current_rule}
                        onChange={(e) => {
                          const rule = e.target.value as DcStudy["rules"]["current_rule"];
                          const factors = rule === "NEC_690_NOM_690" ? [1.25, 1.25] : [1.25];
                          void persist({ ...study, rules: { ...study.rules, current_rule: rule, current_factors: factors } });
                        }}
                      >
                        <option value="IEC_62548">IEC 62548 [verify]</option>
                        <option value="NEC_690_NOM_690">NEC/NOM 690 [verify]</option>
                        <option value="custom">Custom</option>
                      </select>
                    </Field>
                    <Field label="ΔV máx trayecto %"><NumInput value={study.rules.vd_max_pct_path} onChange={(v) => void persist({ ...study, rules: { ...study.rules, vd_max_pct_path: v } })} /></Field>
                    <Field label="Holgura %"><NumInput value={study.rules.cable_slack_pct} onChange={(v) => void persist({ ...study, rules: { ...study.rules, cable_slack_pct: v ?? 0 } })} /></Field>
                    <Field label="Cola m"><NumInput value={study.rules.termination_tail_m} onChange={(v) => void persist({ ...study, rules: { ...study.rules, termination_tail_m: v ?? 0 } })} /></Field>
                    <label className="flex items-center gap-2 text-[12px] text-muted">
                      <input
                        type="checkbox"
                        checked={study.rules.allow_split_tracker}
                        onChange={(e) => void persist({ ...study, rules: { ...study.rules, allow_split_tracker: e.target.checked } })}
                      />
                      Permitir partir tracker
                    </label>
                  </div>
                ) : null}
                {eqTab === "economia" ? (
                  <div className="grid max-w-xl grid-cols-2 gap-2">
                    <Field label="USD/MWh"><NumInput value={study.economics.energy_price_per_mwh} onChange={(v) => void persist({ ...study, economics: { ...study.economics, energy_price_per_mwh: v } })} /></Field>
                    <Field label="Tasa %"><NumInput value={study.economics.discount_rate_pct} onChange={(v) => void persist({ ...study, economics: { ...study.economics, discount_rate_pct: v } })} /></Field>
                    <Field label="Vida años"><NumInput value={study.economics.life_years} onChange={(v) => void persist({ ...study, economics: { ...study.economics, life_years: v } })} /></Field>
                    <Field label="Escalación %"><NumInput value={study.economics.escalation_pct_per_year} onChange={(v) => void persist({ ...study, economics: { ...study.economics, escalation_pct_per_year: v } })} /></Field>
                    <Field label="Degradación %"><NumInput value={study.economics.degradation_pct_per_year} onChange={(v) => void persist({ ...study, economics: { ...study.economics, degradation_pct_per_year: v } })} /></Field>
                    <Field label="Contingencia %"><NumInput value={study.economics.contingency_pct} onChange={(v) => void persist({ ...study, economics: { ...study.economics, contingency_pct: v ?? 0 } })} /></Field>
                  </div>
                ) : null}
                {eqTab === "energia" ? (
                  <div className="space-y-2">
                    <div className="text-[13px]">H_eq {study.energy.heq_h.toFixed(2)} h</div>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        const input = document.createElement("input");
                        input.type = "file";
                        input.accept = ".csv,.xlsx";
                        input.onchange = () => {
                          const f = input.files?.[0];
                          if (!f || !id) return;
                          void api.uploadPvsyst(id, block.id, f).then((energy) => persist({ ...study, energy }));
                        };
                        input.click();
                      }}
                    >
                      Subir PVsyst horario
                    </Button>
                    {study.energy.pvsyst?.inconsistencies?.length ? (
                      <ul className="text-[12px] text-warn">
                        {study.energy.pvsyst.inconsistencies.map((n) => (
                          <li key={n}>{n}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ) : null}
                {eqTab === "cables" ? (
                  <p className="text-[12px] text-muted">
                    R20 IEC 60228 sembrada · <span className="rounded bg-amber/20 px-1 text-amber">verify</span> contra la norma antes de publicar.
                    Ampacidad: el usuario importa tablas (Q9); no se inventan valores.
                  </p>
                ) : null}
                {eqTab === "cajas" ? (
                  <table className="text-[12px]">
                    <thead>
                      <tr className="text-muted"><th>id</th><th>tipo</th><th>entradas</th><th>I asignada</th></tr>
                    </thead>
                    <tbody>
                      {study.box_types.map((b) => (
                        <tr key={b.id}>
                          <td>{b.id}</td>
                          <td>{b.kind}</td>
                          <td>{b.inputs}</td>
                          <td>{b.rated_current_a ?? "— (verify / Q4)"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : null}
                {eqTab === "precios" ? (
                  <PriceLibraryTable
                    libraryId={study.price_library_id}
                    onChangeId={(lid) => void persist({ ...study, price_library_id: lid })}
                  />
                ) : null}
              </div>
            ) : null}

            {study && step === "alternatives" ? (
              <AlternativesPanel study={study} persist={persist} projectId={id!} blockId={block.id} />
            ) : null}

            {study && step === "run" ? (
              <div>
                <Button
                  variant="primary"
                  disabled={busy}
                  onClick={() => {
                    if (!id) return;
                    setBusy(true);
                    void api
                      .runDcStudy(id, block.id)
                      .then(async (res) => {
                        const latest = await api.getDcStudy(id, block.id);
                        if (latest) updateBlock((b) => ({ ...b, dc_study: latest }));
                        return res;
                      })
                      .catch((err: Error) => window.alert(err.message))
                      .finally(() => setBusy(false));
                  }}
                >
                  {t("calcularTodo")}
                </Button>
                <ul className="mt-3 space-y-1 text-[13px]">
                  {(study.results ?? []).map((r) => (
                    <li key={r.alternative_id}>
                      {r.alternative_id} · TCO {r.tco.toFixed(0)} · {r.feasible ? "✓" : "✖"}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {study && step === "compare" ? (
              <div className="space-y-4">
                <div className="overflow-auto">
                  <table className="w-full text-[12px]">
                    <thead>
                      <tr className="text-left text-muted">
                        <th>#</th>
                        <th>Alt</th>
                        <th>CAPEX</th>
                        <th>USD/Wp</th>
                        <th>Pérd. STC %</th>
                        <th>MWh/año</th>
                        <th>VPN</th>
                        <th>TCO</th>
                        <th>ΔV %</th>
                        <th>Cumple</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...results]
                        .sort((a, b) => Number(a.feasible) - Number(b.feasible) || a.tco - b.tco)
                        .map((r, i) => (
                          <tr key={r.alternative_id} className="border-t border-line">
                            <td>{i + 1}</td>
                            <td>{r.alternative_id}</td>
                            <td>{r.capex_total.toFixed(0)}</td>
                            <td>{r.capex_per_wp.toFixed(4)}</td>
                            <td>{r.loss_stc_pct.toFixed(2)}</td>
                            <td>{r.loss_annual_mwh.toFixed(2)}</td>
                            <td>{r.npv_losses.toFixed(0)}</td>
                            <td>{r.tco.toFixed(0)}</td>
                            <td>{r.vd_max_path_pct.toFixed(2)}</td>
                            <td>{r.feasible ? "✓" : "✖"}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
                <div className="grid gap-4 lg:grid-cols-2">
                  <Card className="p-2">
                    <div className="mb-1 text-[12px] text-muted">{t("capexVsPerdidas")}</div>
                    <CapexLossScatter results={results} />
                  </Card>
                  <Card className="p-2">
                    <div className="mb-1 text-[12px] text-muted">{t("capexApilado")}</div>
                    <CapexStackedBar results={results} />
                  </Card>
                </div>
                <div className="flex gap-2">
                  <Button
                    onClick={() => {
                      if (!id) return;
                      void api.exportDcStudyXlsx(id, block.id).then((b) => downloadBlob(`Estudio_DC_${block.name}.xlsx`, b));
                    }}
                  >
                    {t("exportarXlsx")}
                  </Button>
                  <Button variant="ghost" onClick={() => downloadJson(`${project?.name.replace(/\s+/g, "_")}.pvdes.json`, project)}>
                    {t("exportarPvdes")}
                  </Button>
                </div>
              </div>
            ) : null}

            <div className="mt-6 flex justify-between">
              <Button variant="ghost" disabled={STEPS.indexOf(step) === 0} onClick={() => go(STEPS[STEPS.indexOf(step) - 1])}>
                {t("anterior")}
              </Button>
              <Button variant="primary" disabled={STEPS.indexOf(step) === STEPS.length - 1} onClick={() => go(STEPS[STEPS.indexOf(step) + 1])}>
                {t("siguiente")}
              </Button>
            </div>
          </div>
          <LintDrawer items={lint} />
        </div>
        {id ? (
          <DxfImportDialog
            open={dxfOpen}
            projectId={id}
            blockId={block.id}
            onClose={() => setDxfOpen(false)}
            onApplied={(p) => {
              replaceProject(p);
              setDxfOpen(false);
            }}
          />
        ) : null}
      </div>
    </I18nContext.Provider>
  );
}

function AlternativesPanel({
  study,
  persist,
  projectId,
  blockId,
}: {
  study: DcStudy;
  persist: (s: DcStudy) => Promise<void>;
  projectId: string;
  blockId: string;
}) {
  const [templates, setTemplates] = useState<{ id: string; name_es: string }[]>([]);
  useEffect(() => {
    void api.dcStudyTemplates(projectId, blockId).then((t) => setTemplates(t.map((x) => ({ id: x.id, name_es: x.name_es }))));
  }, [projectId, blockId]);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card className="p-3">
        <div className="mb-2 text-[12px] text-muted">Plantillas</div>
        {templates.map((tmpl) => (
          <div key={tmpl.id} className="flex items-center justify-between py-1 text-[13px]">
            <span>{tmpl.name_es}</span>
            <Button
              variant="ghost"
              onClick={() => void api.addDcAlternative(projectId, blockId, tmpl.id).then((alt) => persist({ ...study, alternatives: [...study.alternatives, alt] }))}
            >
              +
            </Button>
          </div>
        ))}
      </Card>
      <Card className="p-3">
        <div className="mb-2 text-[12px] text-muted">Alternativas</div>
        <table className="w-full text-[12px]">
          <thead>
            <tr className="text-left text-muted">
              <th>ID</th>
              <th>Nombre</th>
              <th>Longitudes</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {study.alternatives.map((alt) => (
              <tr key={alt.id} className="border-t border-line">
                <td>{alt.id}</td>
                <td>{alt.name}</td>
                <td>{alt.length_source === "geometry" ? "geometría" : "tabla manual"}</td>
                <td className="flex gap-1">
                  <Button variant="ghost" onClick={() => void api.cloneDcAlternative(projectId, blockId, alt.id).then((c) => persist({ ...study, alternatives: [...study.alternatives, c] }))}>
                    ⧉
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() =>
                      void api.deleteDcAlternative(projectId, blockId, alt.id).then(() =>
                        persist({ ...study, alternatives: study.alternatives.filter((a) => a.id !== alt.id) }),
                      )
                    }
                  >
                    🗑
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
