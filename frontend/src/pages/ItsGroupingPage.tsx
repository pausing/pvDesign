import { useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { api, downloadBlob } from "../api/client";
import { DxfImportDialog } from "../components/DxfImportDialog";
import { ItsConnectionCanvas } from "../components/ItsConnectionCanvas";
import { ItsConnectionGrid } from "../components/ItsConnectionGrid";
import { ItsDistributeDialog } from "../components/ItsDistributeDialog";
import { ItsOptimizeDialog, OptimizePreviewBar, defaultOptimizeForm } from "../components/ItsOptimizeDialog";
import { ItsValidationPanel } from "../components/ItsValidationPanel";
import { AssetPropertiesPanel } from "../components/AssetPropertiesPanel";
import { Button, Card } from "../components/ui";
import { CABLE_METRIC } from "../lib/itsConnections";
import { itsDesignOf, replaceItsBlock, validateItsBlock } from "../lib/itsDesign";
import type {
  ItsConnectionPreview,
  ItsDistributeRequest,
  ItsOptimizePreview,
  ItsOptimizeSettings,
  ItsPvBlock,
} from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

type Tab = "grid" | "canvas" | "excel";

function pickXlsx(): Promise<File> {
  return new Promise((resolve, reject) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) {
        reject(new Error("No file selected"));
        return;
      }
      resolve(file);
    };
    input.click();
  });
}

export function ItsGroupingPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { block, updateBlock, update, project, replaceProject } = useOutletContext<ItsOutletContext>();
  const [canvasSelection, setCanvasSelection] = useState<string[]>([]);
  const [dxfOpen, setDxfOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("canvas");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<ItsConnectionPreview | null>(null);
  const pending = useRef<File | null>(null);
  const [autoNote, setAutoNote] = useState<string | null>(null);
  const [optOpen, setOptOpen] = useState(false);
  const [optForm, setOptForm] = useState<ItsOptimizeSettings>(() => defaultOptimizeForm(block));
  const [optError, setOptError] = useState<string | null>(null);
  const [optPreview, setOptPreview] = useState<ItsOptimizePreview | null>(null);
  const [optBlock, setOptBlock] = useState<ItsPvBlock | null>(null);
  const [distOpen, setDistOpen] = useState(false);
  const [distError, setDistError] = useState<string | null>(null);
  const [distForm, setDistForm] = useState<ItsDistributeRequest>({
    mode: "nearest",
    scope: "block",
    tracker_ids: [],
    target: "all",
    cb_ids: [],
    apply: true,
  });

  const validation = useMemo(() => validateItsBlock(optBlock ?? block), [block, optBlock]);

  const replaceBlock = (next: ItsPvBlock) => {
    update((p) => ({ ...p, its_design: replaceItsBlock(itsDesignOf(p), next) }));
  };

  const downloadTemplate = async () => {
    if (!id) return;
    try {
      const blob = await api.downloadItsConnectionTemplate(id, block.id);
      downloadBlob("its_connections_template.xlsx", blob);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Template download failed");
    }
  };

  const exportTable = async () => {
    if (!id) return;
    try {
      const blob = await api.exportItsConnections(id, block.id);
      downloadBlob("its_connections.xlsx", blob);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Export failed");
    }
  };

  const chooseFile = async () => {
    if (!id) return;
    try {
      const file = await pickXlsx();
      pending.current = file;
      setBusy(true);
      const result = await api.parseItsConnections(id, block.id, file);
      setPreview(result.preview);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Parse failed");
    } finally {
      setBusy(false);
    }
  };

  const commit = async (mode: "replace" | "merge") => {
    if (!id || !pending.current) return;
    try {
      setBusy(true);
      const result = await api.importItsConnections(id, block.id, pending.current, mode);
      if (!result.applied) {
        setPreview(result.preview);
        window.alert(result.preview.errors.join("\n") || "Import has errors.");
        return;
      }
      replaceBlock(result.block);
      setPreview(null);
      pending.current = null;
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Import failed");
    } finally {
      setBusy(false);
    }
  };

  const autoAssign = async (levelId: string | null) => {
    if (!id) return;
    try {
      setBusy(true);
      const result = await api.autoAssignItsConnections(id, block.id, levelId);
      replaceBlock(result.block);
      setAutoNote(
        result.unassigned_count
          ? `Auto-assign left ${result.unassigned_count} asset(s) unassigned (capacity).`
          : "Auto-assign finished. All children that fit were placed.",
      );
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Auto-assign failed");
    } finally {
      setBusy(false);
    }
  };

  const openOptimize = () => {
    setOptForm(defaultOptimizeForm(block));
    setOptError(null);
    setOptOpen(true);
  };

  const persistSettings = (settings: ItsOptimizeSettings) => {
    setOptForm(settings);
    updateBlock((current) => ({ ...current, optimize_settings: settings }));
  };

  const runOptimize = async () => {
    if (!id) return;
    try {
      setBusy(true);
      setOptError(null);
      persistSettings(optForm);
      const result = await api.optimizeItsConnections(id, block.id, {
        level_id: optForm.level_id,
        max_inputs: optForm.max_inputs,
        string_cable_cost_per_m: optForm.string_cable_cost_per_m,
        downstream_cable_cost_per_m: optForm.downstream_cable_cost_per_m,
        box_cost: optForm.box_cost,
        extra_boxes: optForm.extra_boxes,
        box_count: optForm.box_count,
        optimize_downstream: optForm.optimize_downstream,
        seed: optForm.seed,
        apply: false,
      });
      setOptPreview(result.preview);
      setOptBlock(result.block);
      setOptOpen(false);
      setAutoNote(null);
    } catch (err) {
      setOptError(err instanceof Error ? err.message : "Optimize failed");
    } finally {
      setBusy(false);
    }
  };

  const applyOptimize = async () => {
    if (!id) return;
    try {
      setBusy(true);
      const result = await api.optimizeItsConnections(id, block.id, {
        level_id: optForm.level_id,
        max_inputs: optForm.max_inputs,
        string_cable_cost_per_m: optForm.string_cable_cost_per_m,
        downstream_cable_cost_per_m: optForm.downstream_cable_cost_per_m,
        box_cost: optForm.box_cost,
        extra_boxes: optForm.extra_boxes,
        box_count: optForm.box_count,
        optimize_downstream: optForm.optimize_downstream,
        seed: optForm.seed,
        apply: true,
      });
      replaceBlock(result.block);
      setOptPreview(null);
      setOptBlock(null);
      setAutoNote(
        `Optimize applied · ${result.preview.after.string_length_m.toFixed(1)} m cable · $${result.preview.after.total_cost.toFixed(0)} · ${result.preview.after.box_count} boxes.`,
      );
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Apply failed");
    } finally {
      setBusy(false);
    }
  };

  const cancelOptimize = () => {
    setOptPreview(null);
    setOptBlock(null);
  };

  const canvasBlock = optBlock ?? block;

  return (
    <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[1fr_300px]">
      <section className="flex min-h-0 flex-col overflow-hidden border-b border-line lg:border-b-0 lg:border-r">
        <div className="border-b border-line px-4 py-3">
          <h2 className="text-[15px] font-medium">Connections</h2>
          <p className="text-[12px] text-muted">
            One connection table is the source of truth. Each table-field cell is one tracker (same as
            a DXF tracker). Select trackers on the canvas and assign them to a combiner, or distribute
            them automatically. String-to-CB cables start at the tracker end closest to the combiner;
            length is {CABLE_METRIC} (metres). Split a tracker’s strings only in the Table tab.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 border-b border-line px-4 py-2">
          {(
            [
              ["canvas", "Canvas"],
              ["grid", "Table"],
              ["excel", "Excel"],
            ] as const
          ).map(([key, label]) => (
            <Button key={key} variant={tab === key ? "primary" : "default"} onClick={() => setTab(key)}>
              {label}
            </Button>
          ))}
          <Button variant="ghost" onClick={() => id && navigate(`/its/${id}/quantities`)}>
            Quantities
          </Button>
        </div>
        {autoNote ? <p className="border-b border-line px-4 py-2 text-[12px] text-accent">{autoNote}</p> : null}
        {optPreview ? (
          <OptimizePreviewBar preview={optPreview} onApply={() => void applyOptimize()} onCancel={cancelOptimize} busy={busy} />
        ) : null}
        {tab === "grid" ? <ItsConnectionGrid block={block} onChange={(next) => updateBlock(() => next)} /> : null}
        {tab === "canvas" ? (
          <ItsConnectionCanvas
            block={canvasBlock}
            onChange={(next) => updateBlock(() => next)}
            onAutoAssign={autoAssign}
            onOptimize={openOptimize}
            onDistribute={({ trackers, cbs }) => {
              setDistError(null);
              setDistForm((prev) => ({
                ...prev,
                tracker_ids: trackers,
                cb_ids: cbs,
                field_id: null,
                scope: trackers.length ? "selected" : "block",
                target: cbs.length ? "selected" : "all",
              }));
              setDistOpen(true);
            }}
            onImportDxf={() => setDxfOpen(true)}
            crs={project?.crs}
            busy={busy}
            readOnly={Boolean(optBlock)}
            focusId={search.get("focus")}
            onSelectionChange={setCanvasSelection}
          />
        ) : null}
        <ItsDistributeDialog
          open={distOpen}
          form={distForm}
          onChange={setDistForm}
          onClose={() => setDistOpen(false)}
          busy={busy}
          error={distError}
          selectedTrackers={distForm.tracker_ids.length}
          selectedCbs={distForm.cb_ids.length}
          onRun={() => {
            void (async () => {
              if (!id) return;
              try {
                setBusy(true);
                setDistError(null);
                const result = await api.distributeItsTrackers(id, block.id, { ...distForm, apply: true });
                replaceBlock(result.block);
                setDistOpen(false);
                setAutoNote(result.report.message);
              } catch (err) {
                setDistError(err instanceof Error ? err.message : "Distribute failed");
              } finally {
                setBusy(false);
              }
            })();
          }}
        />
        <ItsOptimizeDialog
          open={optOpen}
          block={block}
          form={optForm}
          onChange={persistSettings}
          onClose={() => setOptOpen(false)}
          onRun={() => void runOptimize()}
          busy={busy}
          error={optError}
        />
        {id ? (
          <DxfImportDialog
            open={dxfOpen}
            projectId={id}
            blockId={block.id}
            onClose={() => setDxfOpen(false)}
            onApplied={(next) => replaceProject(next)}
          />
        ) : null}
        {tab === "excel" ? (
          <div className="space-y-3 overflow-auto p-4">
            <p className="text-[13px] text-muted">
              Download a template generated from this plant’s electrical levels (one row per string,
              a column per level, plus capacity and cable length). Parse to preview, then replace or
              merge.
            </p>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => void downloadTemplate()}>Download template</Button>
              <Button onClick={() => void exportTable()}>Export current table</Button>
              <Button variant="primary" disabled={busy} onClick={() => void chooseFile()}>
                Upload workbook
              </Button>
            </div>
            {preview ? (
              <Card className="space-y-2 p-3">
                <p className="text-[13px]">
                  {preview.rows} string rows · {preview.assignments} parent links
                </p>
                {preview.errors.length ? (
                  <div className="max-h-32 overflow-auto text-[12px] text-danger">
                    {preview.errors.map((err) => (
                      <p key={err}>{err}</p>
                    ))}
                  </div>
                ) : (
                  <p className="text-[12px] text-accent">No parse errors.</p>
                )}
                {preview.warnings.slice(0, 8).map((w) => (
                  <p key={w} className="text-[11px] text-warn">
                    {w}
                  </p>
                ))}
                <div className="flex gap-2">
                  <Button variant="primary" disabled={busy || preview.errors.length > 0} onClick={() => void commit("replace")}>
                    Replace
                  </Button>
                  <Button disabled={busy || preview.errors.length > 0} onClick={() => void commit("merge")}>
                    Merge
                  </Button>
                </div>
              </Card>
            ) : null}
          </div>
        ) : null}
      </section>
      <aside className="flex min-h-0 flex-col overflow-hidden">
        {project ? (
          <AssetPropertiesPanel
            project={project}
            block={canvasBlock}
            selectedIds={canvasSelection}
            onChange={(next) => updateBlock(() => next)}
            onOpenList={() => id && navigate(`/its/${id}/asset-list`)}
          />
        ) : null}
        <div className="border-t border-line p-4">
          <ItsValidationPanel validation={validation} />
          <p className="mt-3 text-[11px] text-muted">
            Grouping is this connection view. Hierarchy sets which levels exist; Quantities creates
            the instances you wire here. Optimize/Distribute never move trackers; manual edits here can.
          </p>
        </div>
      </aside>
    </div>
  );
}
