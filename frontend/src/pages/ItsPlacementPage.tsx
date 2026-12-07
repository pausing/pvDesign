import { useEffect, useMemo, useState } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { AssetPropertiesPanel } from "../components/AssetPropertiesPanel";
import { ItsPlantCanvas } from "../components/ItsPlantCanvas";
import { ItsValidationPanel } from "../components/ItsValidationPanel";
import { Button, Field, NumInput } from "../components/ui";
import { blockMetreScale, hasGeo } from "../lib/geo";
import { useBlockHistory } from "../lib/itsHistory";
import {
  deleteAssets,
  placeNewAsset,
  rotateAssets,
  setAbsolutePosition,
  translateAssetsCanvas,
} from "../lib/itsPlacement";
import { DEFAULT_PLACEMENT_SETTINGS, nudgeDelta, placementSettingsOf } from "../lib/itsSnap";
import { listTrackers } from "../lib/itsTrackers";
import { assetAnchor } from "../lib/itsConnections";
import { validateItsBlock } from "../lib/itsDesign";
import type { ItsPlacementSettings } from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

type PlaceKind = "tracker" | "string_box" | "sectioning_box" | "its";

export function ItsPlacementPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { block, updateBlock, project } = useOutletContext<ItsOutletContext>();
  const [selection, setSelection] = useState<string[]>([]);
  const [placeKind, setPlaceKind] = useState<PlaceKind | null>(null);
  const [dx, setDx] = useState<number | null>(0);
  const [dy, setDy] = useState<number | null>(0);
  const [absX, setAbsX] = useState<number | null>(null);
  const [absY, setAbsY] = useState<number | null>(null);
  const [rot, setRot] = useState<number | null>(0);
  const history = useBlockHistory(block, (next) => updateBlock(() => next));
  const settings = placementSettingsOf(block.placement_settings);
  const metre = blockMetreScale(block);
  const validation = useMemo(() => validateItsBlock(block), [block]);
  const geo = hasGeo(block);

  const patchSettings = (partial: Partial<ItsPlacementSettings>) => {
    updateBlock((current) => ({
      ...current,
      placement_settings: { ...placementSettingsOf(current.placement_settings), ...partial },
    }));
  };

  const canvasDelta = (lx: number, ly: number) => ({ x: lx / metre.sx, y: ly / metre.sy });

  const selectedCenter = () => {
    const unit = listTrackers(block).find((t) => t.id === selection[0]);
    const item = block.items.find((i) => i.id === selection[0]);
    if (unit) return { x: ((unit.x0 + unit.x1) / 2) * metre.sx, y: ((unit.y0 + unit.y1) / 2) * metre.sy };
    if (item) {
      const a = assetAnchor(item, block);
      return { x: a.x * metre.sx, y: a.y * metre.sy };
    }
    return { x: 0, y: 0 };
  };

  useEffect(() => {
    if (selection.length !== 1) return;
    const c = selectedCenter();
    setAbsX(Math.round(c.x * 1000) / 1000);
    setAbsY(Math.round(c.y * 1000) / 1000);
    const unit = listTrackers(block).find((t) => t.id === selection[0]);
    const item = block.items.find((i) => i.id === selection[0]);
    setRot(unit?.rotationDeg ?? item?.rotation_deg ?? 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selection.join(","), block.id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "Escape") {
        setPlaceKind(null);
        setSelection([]);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) history.redo();
        else history.undo();
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        e.preventDefault();
        setSelection([
          ...listTrackers(block).map((t) => t.id),
          ...block.items.filter((i) => i.kind !== "table").map((i) => i.id),
        ]);
      } else if (e.key === "Delete" || e.key === "Backspace") {
        if (!selection.length) return;
        e.preventDefault();
        if (window.confirm(`Delete ${selection.length} asset(s)?`)) history.commit(deleteAssets(block, selection));
        setSelection([]);
      } else if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) {
        if (!selection.length) return;
        e.preventDefault();
        const step = nudgeDelta(
          e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0,
          e.key === "ArrowUp" ? (geo ? 1 : -1) : e.key === "ArrowDown" ? (geo ? -1 : 1) : 0,
          settings,
          e.shiftKey,
        );
        const d = canvasDelta(step.x, step.y);
        history.commit(translateAssetsCanvas(block, selection, d.x, d.y));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px]">
      <section className="flex min-h-0 flex-col overflow-hidden border-b border-line lg:border-b-0 lg:border-r">
        <div className="border-b border-line px-4 py-3">
          <h2 className="text-[15px] font-medium">Placement</h2>
          <p className="text-[12px] text-muted">
            Move assets on the same canvas as Grouping. Drag, type coordinates, or nudge with arrow keys (one grid
            step; Shift = 10). Magnet snap is per plant. Manual tracker moves are allowed here. Optimize/Distribute
            still never move trackers.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 border-b border-line px-4 py-2">
          <Button variant={placeKind === null ? "primary" : "default"} onClick={() => setPlaceKind(null)}>
            Select
          </Button>
          {(
            [
              ["string_box", "Add CB"],
              ["sectioning_box", "Add SB"],
              ["its", "Add ITS"],
              ["tracker", "Add tracker"],
            ] as const
          ).map(([kind, label]) => (
            <Button key={kind} variant={placeKind === kind ? "primary" : "default"} onClick={() => setPlaceKind(kind)}>
              {label}
            </Button>
          ))}
          <Button
            variant="danger"
            disabled={!selection.length}
            onClick={() => {
              if (!window.confirm(`Delete ${selection.length} asset(s)?`)) return;
              history.commit(deleteAssets(block, selection));
              setSelection([]);
            }}
          >
            Delete
          </Button>
          <Button variant="ghost" disabled={!history.canUndo} onClick={() => history.undo()}>
            Undo
          </Button>
          <Button variant="ghost" disabled={!history.canRedo} onClick={() => history.redo()}>
            Redo
          </Button>
        </div>
        <ItsPlantCanvas
          mode="placement"
          block={block}
          onViewChange={(next) => updateBlock(() => next)}
          onCommit={(next) => history.commit(next)}
          crs={project?.crs}
          focusId={search.get("focus")}
          selection={selection}
          onSelectionChange={setSelection}
          placeKind={placeKind}
          onPlace={(x, y) => {
            if (!placeKind) return;
            const next = placeNewAsset(block, placeKind, x, y);
            history.commit(next);
            setPlaceKind(null);
          }}
        />
      </section>
      <aside className="flex min-h-0 flex-col overflow-auto">
        <div className="space-y-3 overflow-auto border-b border-line p-4">
          <h3 className="text-[13px] font-medium">Grid magnet</h3>
          <label className="flex items-center gap-2 text-[12px] text-muted">
            <input type="checkbox" checked={settings.magnet} onChange={(e) => patchSettings({ magnet: e.target.checked })} />
            Magnet on
          </label>
          <label className="flex items-center gap-2 text-[12px] text-muted">
            <input type="checkbox" checked={settings.show_grid} onChange={(e) => patchSettings({ show_grid: e.target.checked })} />
            Show grid
          </label>
          <label className="flex items-center gap-2 text-[12px] text-muted">
            <input
              type="checkbox"
              checked={settings.snap_to_asset}
              onChange={(e) => patchSettings({ snap_to_asset: e.target.checked })}
            />
            Snap to asset centres/edges
          </label>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Step X (m)">
              <NumInput value={settings.step_x} step={0.1} min={0.01} onChange={(v) => patchSettings({ step_x: v ?? 1 })} />
            </Field>
            <Field label="Step Y (m)">
              <NumInput value={settings.step_y} step={0.1} min={0.01} onChange={(v) => patchSettings({ step_y: v ?? 1 })} />
            </Field>
            <Field label="Origin X0 (m)">
              <NumInput value={settings.origin_x} step={0.1} onChange={(v) => patchSettings({ origin_x: v ?? 0 })} />
            </Field>
            <Field label="Origin Y0 (m)">
              <NumInput value={settings.origin_y} step={0.1} onChange={(v) => patchSettings({ origin_y: v ?? 0 })} />
            </Field>
            <Field label="Grid rotation (deg)" className="col-span-2">
              <NumInput value={settings.rotation_deg} step={0.1} onChange={(v) => patchSettings({ rotation_deg: v ?? 0 })} />
            </Field>
          </div>
          <Button variant="ghost" onClick={() => patchSettings(DEFAULT_PLACEMENT_SETTINGS)}>
            Reset grid
          </Button>
          {selection.length === 1 ? (
            <>
              <h3 className="text-[13px] font-medium">Position</h3>
              <div className="grid grid-cols-2 gap-2">
                <Field label="X (m)">
                  <NumInput value={absX} step={0.01} onChange={setAbsX} />
                </Field>
                <Field label="Y (m)">
                  <NumInput value={absY} step={0.01} onChange={setAbsY} />
                </Field>
                <Field label="Rotation (deg)" className="col-span-2">
                  <NumInput value={rot} step={0.1} onChange={setRot} />
                </Field>
              </div>
              <Button
                variant="primary"
                onClick={() => {
                  const id0 = selection[0];
                  let next = block;
                  if (absX != null && absY != null) {
                    next = setAbsolutePosition(next, id0, absX / metre.sx, absY / metre.sy);
                  }
                  if (rot != null) next = rotateAssets(next, [id0], rot);
                  history.commit(next);
                }}
              >
                Apply X/Y
              </Button>
            </>
          ) : null}
          {selection.length > 0 ? (
            <>
              <h3 className="text-[13px] font-medium">Relative move</h3>
              <div className="grid grid-cols-2 gap-2">
                <Field label="dX (m)">
                  <NumInput value={dx} step={0.1} onChange={setDx} />
                </Field>
                <Field label="dY (m)">
                  <NumInput value={dy} step={0.1} onChange={setDy} />
                </Field>
              </div>
              <Button
                onClick={() => {
                  const d = canvasDelta(dx ?? 0, dy ?? 0);
                  history.commit(translateAssetsCanvas(block, selection, d.x, d.y));
                }}
              >
                Move selection
              </Button>
            </>
          ) : (
            <p className="text-[12px] text-muted">Select assets to drag, type X/Y, or nudge with arrows.</p>
          )}
        </div>
        {project ? (
          <AssetPropertiesPanel
            project={project}
            block={block}
            selectedIds={selection}
            onChange={(next) => history.commit(next)}
            onOpenList={() => id && navigate(`/its/${id}/asset-list`)}
          />
        ) : null}
        <div className="border-t border-line p-4">
          <ItsValidationPanel validation={validation} />
        </div>
      </aside>
    </div>
  );
}
