import { useEffect, useMemo, useState } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { AssetPropertiesPanel } from "../components/AssetPropertiesPanel";
import { ItsPlantCanvas } from "../components/ItsPlantCanvas";
import { ItsValidationPanel } from "../components/ItsValidationPanel";
import { Button, Field, NumInput } from "../components/ui";
import { blockMetreScale, hasGeo } from "../lib/geo";
import {
  alignPoses,
  distributePoses,
  gridNm,
  matchRotation,
  mirrorPoses,
  rowEw,
  stackNs,
  type Align,
  type Anchor,
  type ArrangeGeom,
  type ArrangePose,
  type EwDir,
  type NsDir,
  type SortOrder,
} from "../lib/itsArrange";
import { idsOfType } from "../lib/itsConnect";
import { useBlockHistory } from "../lib/itsHistory";
import {
  applyArrangePoses,
  deleteAssets,
  placeNewAsset,
  rotateAssets,
  setAbsolutePosition,
  translateAssetsCanvas,
} from "../lib/itsPlacement";
import { DEFAULT_PLACEMENT_SETTINGS, nudgeDelta, placementSettingsOf } from "../lib/itsSnap";
import { descendantTrackerIds, listTrackers, parentIdOfSelection } from "../lib/itsTrackers";
import { assetAnchor } from "../lib/itsConnections";
import { firstSpec, validateItsBlock } from "../lib/itsDesign";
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
  const [menu, setMenu] = useState<{ x: number; y: number; id: string | null } | null>(null);
  const [anchor, setAnchor] = useState<Anchor>("first");
  const [sort, setSort] = useState<SortOrder>("current");
  const [nsDir, setNsDir] = useState<NsDir>("south");
  const [ewDir, setEwDir] = useState<EwDir>("east");
  const [gap, setGap] = useState<number | null>(null);
  const [pitch, setPitch] = useState<number | null>(null);
  const [cols, setCols] = useState<number | null>(2);
  const [preview, setPreview] = useState<ArrangePose[] | null>(null);
  const history = useBlockHistory(block, (next) => updateBlock(() => next));
  const settings = placementSettingsOf(block.placement_settings);
  const metre = blockMetreScale(block);
  const validation = useMemo(() => validateItsBlock(block), [block]);
  const geo = hasGeo(block);
  const yUp = geo;
  const trackerSpec = firstSpec(block, "tracker");
  const defaultPitch =
    settings.row_pitch_m && settings.row_pitch_m > 0
      ? settings.row_pitch_m
      : (trackerSpec?.table_width_m && trackerSpec.table_width_m > 0 ? trackerSpec.table_width_m : 2.4) + 0.5;

  const patchSettings = (partial: Partial<ItsPlacementSettings>) => {
    updateBlock((current) => ({
      ...current,
      placement_settings: { ...placementSettingsOf(current.placement_settings), ...partial },
    }));
  };

  const canvasDelta = (lx: number, ly: number) => ({ x: lx / metre.sx, y: ly / metre.sy });

  const selectedGeoms = (): ArrangeGeom[] => {
    const ids = new Set(selection);
    const out: ArrangeGeom[] = [];
    for (const unit of listTrackers(block)) {
      if (!ids.has(unit.id)) continue;
      out.push({
        id: unit.id,
        cx: ((unit.x0 + unit.x1) / 2) * metre.sx,
        cy: ((unit.y0 + unit.y1) / 2) * metre.sy,
        length: (unit.y1 - unit.y0) * metre.sy,
        width: (unit.x1 - unit.x0) * metre.sx,
        rotation: unit.rotationDeg,
      });
    }
    return out;
  };

  const toCanvasPoses = (poses: ArrangePose[]) =>
    poses.map((p) => ({ ...p, x: p.x / metre.sx, y: p.y / metre.sy }));

  const ghosts = (preview ?? []).map((p) => {
    const unit = listTrackers(block).find((t) => t.id === p.id);
    return {
      x: p.x / metre.sx,
      y: p.y / metre.sy,
      rotation: p.rotation,
      w: unit ? unit.x1 - unit.x0 : 12,
      h: unit ? unit.y1 - unit.y0 : 22,
    };
  });

  const runPreview = (poses: ArrangePose[]) => setPreview(poses);
  const applyPoses = (poses: ArrangePose[]) => {
    history.commit(applyArrangePoses(block, toCanvasPoses(poses)));
    setPreview(null);
  };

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

  const liveCenter = selection.length === 1 ? selectedCenter() : null;
  useEffect(() => {
    if (!liveCenter) return;
    setAbsX(Math.round(liveCenter.x * 1000) / 1000);
    setAbsY(Math.round(liveCenter.y * 1000) / 1000);
    const unit = listTrackers(block).find((t) => t.id === selection[0]);
    const item = block.items.find((i) => i.id === selection[0]);
    setRot(unit?.rotationDeg ?? item?.rotation_deg ?? 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selection.join(","), liveCenter?.x, liveCenter?.y]);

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
            Drag a CB/SB/ITS to move it (grid magnet + undo). Double-click or Alt-click a box to select its trackers —
            or use Select children. Rotation 0 = tracker axis N-S. Optimize/Distribute still never move trackers.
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
          <Button variant="ghost" onClick={() => setSelection(idsOfType(block, "tracker"))}>
            All trackers
          </Button>
          <Button variant="ghost" onClick={() => setSelection(idsOfType(block, "string_box"))}>
            All CB
          </Button>
          <Button variant="ghost" onClick={() => setSelection(idsOfType(block, "sectioning_box"))}>
            All SB
          </Button>
          <Button
            variant="ghost"
            disabled={!selection.length}
            onClick={() => history.commit(rotateAssets(block, selection, 0))}
          >
            Set selected to N-S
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
          onContext={setMenu}
          ghosts={ghosts}
          placeKind={placeKind}
          onPlace={(x, y) => {
            if (!placeKind) return;
            const next = placeNewAsset(block, placeKind, x, y);
            history.commit(next);
            setPlaceKind(null);
          }}
        />
        {menu ? (
          <div
            className="fixed z-30 min-w-44 rounded-md border border-line bg-panel py-1 text-[13px] shadow-lg"
            style={{ left: menu.x, top: menu.y }}
            onMouseLeave={() => setMenu(null)}
          >
            <button
              className="block w-full px-3 py-1.5 text-left hover:bg-raised"
              onClick={() => {
                if (!menu.id) return;
                const kids = descendantTrackerIds(block, menu.id);
                setSelection(kids.length ? kids : [menu.id]);
                setMenu(null);
              }}
            >
              Select children of CB/SB (or double-click / Alt-click)
            </button>
            <button
              className="block w-full px-3 py-1.5 text-left hover:bg-raised"
              onClick={() => {
                if (!menu.id) return;
                const parent = parentIdOfSelection(block, menu.id);
                if (parent) setSelection([parent]);
                setMenu(null);
              }}
            >
              Select parent
            </button>
            <button
              className="block w-full px-3 py-1.5 text-left hover:bg-raised"
              onClick={() => {
                history.commit(rotateAssets(block, selection, 0));
                setMenu(null);
              }}
            >
              Set selected to N-S
            </button>
          </div>
        ) : null}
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
          <h3 className="text-[13px] font-medium">Symbols (m)</h3>
          <div className="grid grid-cols-3 gap-2">
            <Field label="CB">
              <NumInput value={settings.symbol_cb_m} step={0.1} min={0.2} onChange={(v) => patchSettings({ symbol_cb_m: v ?? 2 })} />
            </Field>
            <Field label="SB">
              <NumInput value={settings.symbol_sb_m} step={0.1} min={0.2} onChange={(v) => patchSettings({ symbol_sb_m: v ?? 2.8 })} />
            </Field>
            <Field label="ITS">
              <NumInput value={settings.symbol_its_m} step={0.1} min={0.2} onChange={(v) => patchSettings({ symbol_its_m: v ?? 6 })} />
            </Field>
          </div>
          <Field label="N-S warning (deg)">
            <NumInput
              value={settings.ns_tolerance_deg}
              step={0.5}
              min={0}
              onChange={(v) => patchSettings({ ns_tolerance_deg: v ?? 5 })}
            />
          </Field>
          {selection.length > 0 ? (
            <>
              <h3 className="text-[13px] font-medium">Selection</h3>
              <div className="flex flex-wrap gap-1">
                <Button
                  variant="ghost"
                  title="Select trackers under this CB/SB (also double-click or Alt-click the box)"
                  onClick={() => {
                    const id = selection[0];
                    const kids = descendantTrackerIds(block, id);
                    if (kids.length) setSelection(kids);
                  }}
                >
                  Select children
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => {
                    const parent = parentIdOfSelection(block, selection[0]);
                    if (parent) setSelection([parent]);
                  }}
                >
                  Select parent
                </Button>
              </div>
              <h3 className="text-[13px] font-medium">Arrange</h3>
              <p className="text-[11px] text-muted">
                Anchor stays put (first selected, or northmost/westmost). Stack N-S places trackers end to end. Preview
                ghosts, then Apply.
              </p>
              <label className="block text-[11px] text-muted">
                Anchor
                <select
                  className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-[12px]"
                  value={anchor}
                  onChange={(e) => setAnchor(e.target.value as Anchor)}
                >
                  <option value="first">First selected</option>
                  <option value="north">Northmost</option>
                  <option value="west">Westmost</option>
                </select>
              </label>
              <label className="block text-[11px] text-muted">
                Sort
                <select
                  className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-[12px]"
                  value={sort}
                  onChange={(e) => setSort(e.target.value as SortOrder)}
                >
                  <option value="current">Current order</option>
                  <option value="id">By id</option>
                  <option value="y">By Y</option>
                  <option value="x">By X</option>
                </select>
              </label>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Stack gap (m)">
                  <NumInput value={gap ?? settings.stack_gap_m} step={0.1} min={0} onChange={setGap} />
                </Field>
                <label className="block text-[11px] text-muted">
                  Direction
                  <select
                    className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-[12px]"
                    value={nsDir}
                    onChange={(e) => setNsDir(e.target.value as NsDir)}
                  >
                    <option value="south">To south</option>
                    <option value="north">To north</option>
                  </select>
                </label>
              </div>
              <div className="flex flex-wrap gap-1">
                <Button
                  onClick={() =>
                    runPreview(
                      stackNs(selectedGeoms(), selection, {
                        gap: gap ?? settings.stack_gap_m,
                        direction: nsDir,
                        anchor,
                        sort,
                        settings,
                        yUp,
                      }),
                    )
                  }
                >
                  Stack N-S
                </Button>
                <Button
                  onClick={() =>
                    runPreview(
                      rowEw(selectedGeoms(), selection, {
                        pitch: pitch ?? defaultPitch,
                        direction: ewDir,
                        anchor,
                        sort,
                        settings,
                      }),
                    )
                  }
                >
                  Row E-W
                </Button>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Row pitch (m)">
                  <NumInput value={pitch ?? defaultPitch} step={0.1} min={0.01} onChange={setPitch} />
                </Field>
                <label className="block text-[11px] text-muted">
                  Row dir
                  <select
                    className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-[12px]"
                    value={ewDir}
                    onChange={(e) => setEwDir(e.target.value as EwDir)}
                  >
                    <option value="east">East</option>
                    <option value="west">West</option>
                  </select>
                </label>
                <Field label="Grid columns">
                  <NumInput value={cols} step={1} min={1} onChange={setCols} />
                </Field>
              </div>
              <Button
                onClick={() =>
                  runPreview(
                    gridNm(selectedGeoms(), selection, {
                      columns: cols ?? 2,
                      pitchX: pitch ?? defaultPitch,
                      gapY: gap ?? settings.stack_gap_m,
                      anchor,
                      sort,
                      settings,
                      yUp,
                    }),
                  )
                }
              >
                Grid N×M
              </Button>
              <div className="flex flex-wrap gap-1">
                {(["left", "right", "center_x", "top", "bottom", "center_y"] as Align[]).map((mode) => (
                  <Button
                    key={mode}
                    variant="ghost"
                    onClick={() => runPreview(alignPoses(selectedGeoms(), mode, { settings, yUp }))}
                  >
                    {mode.replace("_", " ")}
                  </Button>
                ))}
                <Button variant="ghost" onClick={() => runPreview(distributePoses(selectedGeoms(), "x", { settings }))}>
                  Dist. X
                </Button>
                <Button variant="ghost" onClick={() => runPreview(distributePoses(selectedGeoms(), "y", { settings }))}>
                  Dist. Y
                </Button>
                <Button variant="ghost" onClick={() => runPreview(matchRotation(selectedGeoms(), selection))}>
                  Match rotation
                </Button>
                <Button variant="ghost" onClick={() => runPreview(mirrorPoses(selectedGeoms(), "x", selection, { settings }))}>
                  Mirror X
                </Button>
                <Button variant="ghost" onClick={() => runPreview(mirrorPoses(selectedGeoms(), "y", selection, { settings }))}>
                  Mirror Y
                </Button>
              </div>
              {preview ? (
                <div className="flex gap-1">
                  <Button variant="primary" onClick={() => applyPoses(preview)}>
                    Apply arrange
                  </Button>
                  <Button variant="ghost" onClick={() => setPreview(null)}>
                    Cancel
                  </Button>
                </div>
              ) : null}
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
