import { useMemo, useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { api, downloadBlob } from "../api/client";
import { Button, Card, Field, NumInput, TextInput } from "../components/ui";
import {
  PLANT_ASSET_LABEL,
  PLANT_ASSET_TYPES,
  applyProjectAssetPatch,
  defaultCoordSpace,
  displayXY,
  listProjectAssets,
  type AssetPatch,
} from "../lib/itsInventory";
import { itsDesignOf } from "../lib/itsDesign";
import type { CoordSpace, PlantAssetImportPreview, PlantAssetRow, PlantAssetType } from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

type SortKey = keyof PlantAssetRow | "x" | "y";

function pickXlsx(): Promise<File> {
  return new Promise((resolve, reject) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".xlsx,.xlsm,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) reject(new Error("No file selected"));
      else resolve(file);
    };
    input.click();
  });
}

export function ItsAssetListPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { project, update, replaceProject } = useOutletContext<ItsOutletContext>();
  const hasCrs = Boolean(project?.crs?.epsg);
  const [space, setSpace] = useState<CoordSpace>(() => defaultCoordSpace(project));
  const [typeFilter, setTypeFilter] = useState<PlantAssetType | "all">("all");
  const [blockFilter, setBlockFilter] = useState<string>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "type", dir: 1 });
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<PlantAssetImportPreview | null>(null);
  const [pending, setPending] = useState<File | null>(null);
  const [createNew, setCreateNew] = useState(true);
  const [updateExisting, setUpdateExisting] = useState(true);
  const [deleteMissing, setDeleteMissing] = useState(false);

  const rows = useMemo(() => (project ? listProjectAssets(project) : []), [project]);
  const blocks = project?.its_design?.blocks ?? [];

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = rows.filter((r) => {
      if (typeFilter !== "all" && r.type !== typeFilter) return false;
      if (blockFilter !== "all" && r.pv_block_id !== blockFilter) return false;
      if (!q) return true;
      return [r.id, r.name, r.parent_id, r.parent_name, r.tracker_type, r.type].join(" ").toLowerCase().includes(q);
    });
    const key = sort.key;
    return [...list].sort((a, b) => {
      const av = key === "x" || key === "y" ? displayXY(a, space)[key] : a[key];
      const bv = key === "x" || key === "y" ? displayXY(b, space)[key] : b[key];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * sort.dir;
      return String(av).localeCompare(String(bv)) * sort.dir;
    });
  }, [rows, typeFilter, blockFilter, query, sort, space]);

  const toggleSort = (key: SortKey) => {
    setSort((prev) => (prev.key === key ? { key, dir: prev.dir === 1 ? -1 : 1 } : { key, dir: 1 }));
  };

  const patchRow = (row: PlantAssetRow, patch: AssetPatch) => {
    if (!project) return;
    update((p) => applyProjectAssetPatch(p, row.id, { ...patch, coord_space: space }));
  };

  const groupingPath = (assetId: string) => {
    if (!id) return;
    const module = project?.module === "layout_config";
    if (module) navigate(`/layout-config/${id}?focus=${encodeURIComponent(assetId)}`);
    else navigate(`/its/${id}/grouping?focus=${encodeURIComponent(assetId)}`);
  };

  const exportXlsx = async () => {
    if (!id) return;
    const blob = await api.exportPlantAssets(id, space);
    downloadBlob(`${(project?.name ?? "plant").replace(/\s+/g, "_")}_assets.xlsx`, blob);
  };

  const upload = async () => {
    if (!id) return;
    try {
      const file = await pickXlsx();
      setPending(file);
      setBusy(true);
      const result = await api.parsePlantAssets(id, file, space);
      setPreview(result);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Parse failed");
    } finally {
      setBusy(false);
    }
  };

  const applyImport = async () => {
    if (!id || !pending) return;
    try {
      setBusy(true);
      const result = await api.importPlantAssets(id, pending, {
        coord: space,
        updateExisting,
        createNew,
        deleteMissing,
      });
      if (!result.applied) {
        setPreview(result.preview);
        window.alert(result.preview.errors.join("\n") || "Import has errors.");
        return;
      }
      replaceProject(result.project);
      setPreview(result.preview);
      setPending(null);
    } catch (err) {
      window.alert(err instanceof Error ? err.message : "Import failed");
    } finally {
      setBusy(false);
    }
  };

  const xHead = hasCrs && space === "crs" ? "X (CRS)" : "X (m)";
  const yHead = hasCrs && space === "crs" ? "Y (CRS)" : "Y (m)";

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <div>
          <h2 className="text-[15px] font-medium">Assets list</h2>
          <p className="text-[12px] text-muted">
            Every tracker, combiner, sectioning box, and ITS in the plant. Inline edit autosaves. Click a
            row to zoom on the canvas.
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {hasCrs ? (
            <>
              <Button variant={space === "crs" ? "primary" : "default"} onClick={() => setSpace("crs")}>
                CRS
              </Button>
              <Button variant={space === "local" ? "primary" : "default"} onClick={() => setSpace("local")}>
                Local m
              </Button>
            </>
          ) : null}
          <Button onClick={() => void exportXlsx()}>Download Excel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void upload()}>
            Reimport Excel
          </Button>
          <Button variant="ghost" onClick={() => id && navigate(`/its/${id}/grouping`)}>
            Grouping canvas
          </Button>
        </div>
      </div>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-4 py-2">
        <Field label="Search">
          <TextInput value={query} onChange={setQuery} placeholder="ID, name, parent…" />
        </Field>
        <Field label="Type">
          <select className="text-[13px]" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value as PlantAssetType | "all")}>
            <option value="all">All types</option>
            {PLANT_ASSET_TYPES.map((t) => (
              <option key={t} value={t}>
                {PLANT_ASSET_LABEL[t]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="PV block">
          <select className="text-[13px]" value={blockFilter} onChange={(e) => setBlockFilter(e.target.value)}>
            <option value="all">All blocks</option>
            {blocks.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </Field>
        <span className="mb-1 text-[12px] text-muted">{filtered.length} / {rows.length}</span>
      </div>
      {preview ? (
        <Card className="mx-4 mt-3 space-y-2 p-3">
          <p className="text-[13px]">
            Import preview · {preview.moved.length} moved · {preview.changed.length} changed · {preview.new.length}{" "}
            new · {preview.missing.length} not in file
          </p>
          {preview.errors.length ? (
            <div className="max-h-24 overflow-auto text-[12px] text-danger">
              {preview.errors.map((e) => (
                <p key={e}>{e}</p>
              ))}
            </div>
          ) : (
            <p className="text-[12px] text-accent">No blocking errors.</p>
          )}
          {preview.warnings.slice(0, 8).map((w) => (
            <p key={w} className="text-[11px] text-warn">
              {w}
            </p>
          ))}
          <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted">
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={updateExisting} onChange={(e) => setUpdateExisting(e.target.checked)} />
              Update existing
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={createNew} onChange={(e) => setCreateNew(e.target.checked)} />
              Create new
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={deleteMissing} onChange={(e) => setDeleteMissing(e.target.checked)} />
              Delete missing (off by default)
            </label>
          </div>
          <div className="flex gap-2">
            <Button variant="primary" disabled={busy || preview.errors.length > 0 || !pending} onClick={() => void applyImport()}>
              Apply import
            </Button>
            <Button
              onClick={() => {
                setPreview(null);
                setPending(null);
              }}
            >
              Dismiss
            </Button>
          </div>
        </Card>
      ) : null}
      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full min-w-[1100px] border-collapse text-[12px]">
          <thead className="sticky top-0 bg-panel text-left text-[11px] uppercase tracking-wide text-muted">
            <tr>
              {(
                [
                  ["type", "Type"],
                  ["id", "ID"],
                  ["name", "Name"],
                  ["pv_block", "PV block"],
                  ["x", xHead],
                  ["y", yHead],
                  ["rotation_deg", "Rot"],
                  ["length_m", "Length"],
                  ["width_m", "Width"],
                  ["strings", "Strings"],
                  ["parent_name", "Parent"],
                  ["max_inputs", "Max in"],
                  ["max_current_a", "Max A"],
                ] as [SortKey, string][]
              ).map(([key, label]) => (
                <th key={key} className="cursor-pointer border-b border-line px-2 py-2" onClick={() => toggleSort(key)}>
                  {label}
                  {sort.key === key ? (sort.dir === 1 ? " ↑" : " ↓") : ""}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((row) => {
              const xy = displayXY(row, hasCrs ? space : "local");
              return (
                <tr key={row.id} className="border-b border-line/70 hover:bg-raised/50">
                  <td className="px-2 py-1 text-muted">{PLANT_ASSET_LABEL[row.type]}</td>
                  <td className="px-2 py-1 font-mono text-[11px]">
                    <button type="button" className="text-left text-accent hover:underline" onClick={() => groupingPath(row.id)}>
                      {row.id}
                    </button>
                  </td>
                  <td className="px-2 py-1">
                    <input
                      className="w-full bg-transparent text-[12px]"
                      value={row.name}
                      onChange={(e) => patchRow(row, { name: e.target.value })}
                    />
                  </td>
                  <td className="px-2 py-1">{row.pv_block}</td>
                  <td className="px-2 py-1">
                    <NumInput value={xy.x} step={0.01} onChange={(v) => patchRow(row, { x: v })} />
                  </td>
                  <td className="px-2 py-1">
                    <NumInput value={xy.y} step={0.01} onChange={(v) => patchRow(row, { y: v })} />
                  </td>
                  <td className="px-2 py-1">
                    <NumInput value={row.rotation_deg} step={0.1} onChange={(v) => patchRow(row, { rotation_deg: v })} />
                  </td>
                  <td className="px-2 py-1">
                    {row.type === "tracker" ? (
                      <NumInput value={row.length_m} step={0.1} onChange={(v) => patchRow(row, { length_m: v })} />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1">
                    {row.type === "tracker" ? (
                      <NumInput value={row.width_m} step={0.1} onChange={(v) => patchRow(row, { width_m: v })} />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1">
                    {row.type === "tracker" ? (
                      <NumInput value={row.strings} min={1} onChange={(v) => patchRow(row, { strings: v })} />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1">
                    <select
                      className="w-full bg-transparent text-[12px]"
                      value={row.parent_id ?? ""}
                      onChange={(e) => {
                        const v = e.target.value;
                        patchRow(row, v ? { parent_id: v } : { clear_parent: true, parent_id: null });
                      }}
                    >
                      <option value="">—</option>
                      {itsDesignOf(project)
                        .blocks.flatMap((b) => b.items)
                        .filter((i) => i.kind === "string_box" || i.kind === "sectioning_box" || i.kind === "its")
                        .filter((i) => i.id !== row.id)
                        .map((i) => (
                          <option key={i.id} value={i.id}>
                            {i.name}
                          </option>
                        ))}
                    </select>
                  </td>
                  <td className="px-2 py-1">
                    {row.type !== "tracker" ? (
                      <NumInput value={row.max_inputs} onChange={(v) => patchRow(row, { max_inputs: v })} />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-2 py-1">
                    {row.type !== "tracker" ? (
                      <NumInput value={row.max_current_a} step={0.1} onChange={(v) => patchRow(row, { max_current_a: v })} />
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
