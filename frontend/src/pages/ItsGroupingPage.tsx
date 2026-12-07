import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { api, downloadBlob } from "../api/client";
import { DxfImportDialog } from "../components/DxfImportDialog";
import { ItsPlantCanvas } from "../components/ItsPlantCanvas";
import { ItsConnectionGrid } from "../components/ItsConnectionGrid";
import { ItsDistributeDialog } from "../components/ItsDistributeDialog";
import { ItsOptimizeDialog, OptimizePreviewBar, defaultOptimizeForm } from "../components/ItsOptimizeDialog";
import { ItsValidationPanel } from "../components/ItsValidationPanel";
import { AssetPropertiesPanel } from "../components/AssetPropertiesPanel";
import { Button, Card, TextInput } from "../components/ui";
import { CABLE_METRIC } from "../lib/itsConnections";
import { itsDesignOf, replaceItsBlock, validateItsBlock } from "../lib/itsDesign";
import { useBlockHistory } from "../lib/itsHistory";
import {
  expandSelection,
  idsOfType,
  liveCapacityLabel,
  planConnect,
  selectionStats,
  unconnectedIds,
  validParents,
} from "../lib/itsConnect";
import { assignChildrenToParent, childrenOf, parentOfMap } from "../lib/itsConnections";
import { listTrackers } from "../lib/itsTrackers";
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
  const [toolsOpen, setToolsOpen] = useState(false);
  const [picking, setPicking] = useState(false);
  const [query, setQuery] = useState("");
  const [menu, setMenu] = useState<{ x: number; y: number; id: string | null } | null>(null);
  const [distForm, setDistForm] = useState<ItsDistributeRequest>({
    mode: "nearest",
    scope: "block",
    tracker_ids: [],
    target: "all",
    cb_ids: [],
    apply: true,
  });

  const canvasBlock = optBlock ?? block;
  const history = useBlockHistory(block, (next) => updateBlock(() => next));
  const validation = useMemo(() => validateItsBlock(canvasBlock), [canvasBlock]);
  const stats = useMemo(() => selectionStats(canvasBlock, canvasSelection), [canvasBlock, canvasSelection]);
  const children = useMemo(() => expandSelection(canvasBlock, canvasSelection), [canvasBlock, canvasSelection]);
  const parents = useMemo(() => validParents(canvasBlock, children), [canvasBlock, children]);
  const filteredParents = parents.filter((p) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return p.name.toLowerCase().includes(q) || p.id.toLowerCase().includes(q);
  });
  const trackers = useMemo(() => listTrackers(canvasBlock), [canvasBlock]);
  const trackerIds = useMemo(() => new Set(trackers.map((t) => t.id)), [trackers]);

  const replaceBlock = (next: ItsPvBlock) => {
    update((p) => ({ ...p, its_design: replaceItsBlock(itsDesignOf(p), next) }));
  };

  const applyConnect = (parentId: string | null) => {
    const plan = planConnect(canvasBlock, canvasSelection, parentId);
    if (!plan.valid) {
      window.alert(plan.reason || "Cannot connect.");
      return;
    }
    if (plan.overCapacity) {
      const ok = window.confirm(
        `${plan.reason}\nLive fill would be ${plan.usedInputs} / ${plan.maxInputs ?? "∞"} inputs.\n\nConnect anyway? Split strings only from the Table tab.`,
      );
      if (!ok) return;
    }
    history.commit(assignChildrenToParent(block, plan.childIds, parentId));
    setPicking(false);
    setMenu(null);
  };

  const disconnect = () => {
    const plan = planConnect(canvasBlock, canvasSelection, null);
    history.commit(assignChildrenToParent(block, plan.childIds, null));
    setMenu(null);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tab !== "canvas" || optBlock) return;
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Escape") {
        setPicking(false);
        setMenu(null);
        setToolsOpen(false);
        setCanvasSelection([]);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        e.preventDefault();
        setCanvasSelection([...trackers.map((t) => t.id), ...canvasBlock.items.filter((i) => i.kind !== "table").map((i) => i.id)]);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) history.redo();
        else history.undo();
      } else if (e.key.toLowerCase() === "c" && !e.ctrlKey && !e.metaKey) {
        if (canvasSelection.length) setPicking(true);
      } else if (e.key.toLowerCase() === "d" && !e.ctrlKey && !e.metaKey) {
        disconnect();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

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

  const selectedTrackers = canvasSelection.filter((sid) => trackerIds.has(sid));
  const selectedCbs = canvasSelection.filter((sid) => canvasBlock.items.some((i) => i.id === sid && i.kind === "string_box"));

  return (
    <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px]" onClick={() => setToolsOpen(false)}>
      <section className="flex min-h-0 flex-col overflow-hidden border-b border-line lg:border-b-0 lg:border-r">
        <div className="border-b border-line px-4 py-3">
          <h2 className="text-[15px] font-medium">Grouping</h2>
          <p className="text-[12px] text-muted">
            Select trackers or boxes, then Connect to a parent. Drag boxes on Placement; here, double-click or Alt-click
            a CB/SB to select its trackers. Trackers are N-S (rotation 0 = axis north-south). Cable length is{" "}
            {CABLE_METRIC} (metres).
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
          <Button variant="ghost" disabled={!history.canUndo} onClick={() => history.undo()}>
            Undo
          </Button>
          <Button variant="ghost" disabled={!history.canRedo} onClick={() => history.redo()}>
            Redo
          </Button>
        </div>
        {autoNote ? <p className="border-b border-line px-4 py-2 text-[12px] text-accent">{autoNote}</p> : null}
        {optPreview ? (
          <OptimizePreviewBar preview={optPreview} onApply={() => void applyOptimize()} onCancel={() => { setOptPreview(null); setOptBlock(null); }} busy={busy} />
        ) : null}
        {tab === "grid" ? <ItsConnectionGrid block={block} onChange={(next) => updateBlock(() => next)} /> : null}
        {tab === "canvas" ? (
          <ItsPlantCanvas
            mode="grouping"
            block={canvasBlock}
            onViewChange={(next) => updateBlock(() => next)}
            crs={project?.crs}
            busy={busy}
            readOnly={Boolean(optBlock)}
            focusId={search.get("focus")}
            selection={canvasSelection}
            onSelectionChange={setCanvasSelection}
            picking={picking}
            onPick={(pid) => applyConnect(pid)}
            onContext={setMenu}
            extraToolbar={
              <>
                <Button variant="primary" disabled={!canvasSelection.length || Boolean(optBlock)} onClick={() => setPicking(true)}>
                  Connect to…
                </Button>
                <Button disabled={!canvasSelection.length || Boolean(optBlock)} onClick={disconnect}>
                  Disconnect
                </Button>
                <div className="relative">
                  <Button
                    onClick={(e) => {
                      e.stopPropagation();
                      setToolsOpen((v) => !v);
                    }}
                  >
                    Tools
                  </Button>
                  {toolsOpen ? (
                    <div
                      className="absolute left-0 top-full z-20 mt-1 min-w-48 rounded-md border border-line bg-panel py-1 shadow-lg"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-raised" disabled={busy} onClick={() => { setToolsOpen(false); void autoAssign(null); }}>
                        Auto-assign nearest
                      </button>
                      <button className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-raised" disabled={busy} onClick={() => {
                        setToolsOpen(false);
                        setDistForm((prev) => ({
                          ...prev,
                          tracker_ids: selectedTrackers,
                          cb_ids: selectedCbs,
                          scope: selectedTrackers.length ? "selected" : "block",
                          target: selectedCbs.length ? "selected" : "all",
                        }));
                        setDistOpen(true);
                      }}>
                        Distribute
                      </button>
                      <button className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-raised" disabled={busy} onClick={() => { setToolsOpen(false); setOptForm(defaultOptimizeForm(block)); setOptError(null); setOptOpen(true); }}>
                        Optimize
                      </button>
                      <button className="block w-full px-3 py-1.5 text-left text-[13px] hover:bg-raised" disabled={busy} onClick={() => { setToolsOpen(false); setDxfOpen(true); }}>
                        Import DXF
                      </button>
                    </div>
                  ) : null}
                </div>
              </>
            }
          />
        ) : null}
        {menu ? (
          <div
            className="fixed z-30 min-w-44 rounded-md border border-line bg-panel py-1 text-[13px] shadow-lg"
            style={{ left: menu.x, top: menu.y }}
            onMouseLeave={() => setMenu(null)}
          >
            <button className="block w-full px-3 py-1.5 text-left hover:bg-raised" onClick={() => { setMenu(null); setPicking(true); }}>
              Connect to…
            </button>
            <button className="block w-full px-3 py-1.5 text-left hover:bg-raised" onClick={disconnect}>
              Disconnect
            </button>
            <button
              className="block w-full px-3 py-1.5 text-left hover:bg-raised"
              onClick={() => {
                if (!menu.id) return;
                setCanvasSelection(childrenOf(canvasBlock, menu.id));
                setMenu(null);
              }}
            >
              Select children (or double-click / Alt-click)
            </button>
            <button
              className="block w-full px-3 py-1.5 text-left hover:bg-raised"
              onClick={() => {
                if (!menu.id) return;
                const parent = parentOfMap(canvasBlock)[menu.id];
                const unit = trackers.find((t) => t.id === menu.id);
                const fromStrings = unit ? parentOfMap(canvasBlock)[unit.stringIds[0] ?? ""] : parent;
                if (fromStrings) setCanvasSelection([fromStrings]);
                setMenu(null);
              }}
            >
              Select parent
            </button>
          </div>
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
              Download a template generated from this plant’s electrical levels (one row per string, a column per
              level, plus capacity and cable length). Parse to preview, then replace or merge.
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
      <aside className="flex min-h-0 flex-col overflow-auto">
        <div className="space-y-3 overflow-auto border-b border-line p-4">
          <h3 className="text-[13px] font-medium">Selection</h3>
          <p className="text-[12px] text-muted">
            {stats.assets} asset{stats.assets === 1 ? "" : "s"} · {stats.strings} string{stats.strings === 1 ? "" : "s"}
          </p>
          <div className="flex flex-wrap gap-1">
            <Button onClick={() => setCanvasSelection(idsOfType(canvasBlock, "tracker"))}>All trackers</Button>
            <Button onClick={() => setCanvasSelection(idsOfType(canvasBlock, "string_box"))}>All CB</Button>
            <Button onClick={() => setCanvasSelection(idsOfType(canvasBlock, "sectioning_box"))}>All SB</Button>
            <Button onClick={() => setCanvasSelection(idsOfType(canvasBlock, "its"))}>All ITS</Button>
            <Button onClick={() => setCanvasSelection(unconnectedIds(canvasBlock))}>Unconnected</Button>
          </div>
          <label className="flex flex-col gap-1 text-[12px] text-muted">
            <span>Connect to…</span>
            <TextInput value={query} onChange={setQuery} placeholder="Search valid parents" />
          </label>
          <div className="max-h-40 space-y-1 overflow-auto">
            {filteredParents.map((parent) => {
              const plan = planConnect(canvasBlock, canvasSelection, parent.id);
              return (
                <button
                  key={parent.id}
                  className="flex w-full items-center justify-between rounded-md border border-line px-2 py-1 text-left text-[12px] hover:bg-raised"
                  disabled={!canvasSelection.length}
                  onClick={() => applyConnect(parent.id)}
                >
                  <span>{parent.name}</span>
                  <span className={plan.overCapacity ? "text-danger" : "text-muted"}>
                    {liveCapacityLabel(canvasBlock, parent.id)}
                    {plan.overCapacity ? " over" : ""}
                  </span>
                </button>
              );
            })}
            {!filteredParents.length ? <p className="text-[11px] text-muted">No valid parents for this selection.</p> : null}
          </div>
          <p className="text-[11px] text-muted">C connect · D disconnect · Esc · Ctrl+A · right-click for more</p>
        </div>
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
            Hierarchy sets which levels exist; Quantities creates instances. Placement moves assets on the canvas.
            Optimize and Distribute never move trackers.
          </p>
        </div>
      </aside>
    </div>
  );
}
