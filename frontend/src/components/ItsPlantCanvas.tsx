import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode, type WheelEvent } from "react";
import { Button } from "./ui";
import { ArrangeGhosts, CanvasLegend, ConnectionLines, DEFAULT_CANVAS_LAYERS, EquipmentMarks, FieldOutlines, MagnetGrid, TrackerMarks, type CanvasLayers } from "./ItsCanvasLayers";
import { descendantTrackerIds } from "../lib/itsTrackers";
import { equipmentPointerAction, hitEquipmentAt } from "../lib/itsPointer";
import { GeoBoundary, GeoHud } from "./GeoCanvasLayer";
import { NorthIndicator } from "./NorthIndicator";
import { blockMetreScale, clientToGeoWorld, fitAnyView, hasGeo } from "../lib/geo";
import { assetAnchor } from "../lib/itsConnections";
import { pointInPolygon, rectsOverlap, trackerHit, viewWorldBox } from "../lib/itsGeometry";
import { listTrackers, rectHitsTracker } from "../lib/itsTrackers";
import { placementSettingsOf, snapPoint, type AssetSnapGeom } from "../lib/itsSnap";
import { translateAssetsCanvas } from "../lib/itsPlacement";
import { itemsOf } from "../lib/itsDesign";
import type { ItsPlacedItem, ItsPvBlock, PlantCrs } from "../types/project";

export type ItsCanvasMode = "grouping" | "placement" | "preview";

type Drag =
  | { kind: "pan"; startX: number; startY: number; origX: number; origY: number }
  | { kind: "box"; x0: number; y0: number; x1: number; y1: number }
  | { kind: "lasso"; points: { x: number; y: number }[] }
  | { kind: "move"; ids: string[]; startX: number; startY: number; lastX: number; lastY: number };

type PlaceKind = "tracker" | "string_box" | "sectioning_box" | "its";

type ItsPlantCanvasProps = {
  mode: ItsCanvasMode;
  block: ItsPvBlock;
  onViewChange: (next: ItsPvBlock) => void;
  onCommit?: (next: ItsPvBlock) => void;
  crs?: PlantCrs | null;
  busy?: boolean;
  readOnly?: boolean;
  focusId?: string | null;
  selection: string[];
  onSelectionChange: (ids: string[]) => void;
  picking?: boolean;
  onPick?: (id: string) => void;
  onContext?: (info: { x: number; y: number; id: string | null }) => void;
  placeKind?: PlaceKind | null;
  onPlace?: (x: number, y: number) => void;
  extraToolbar?: ReactNode;
  ghosts?: { x: number; y: number; rotation: number; w: number; h: number }[];
};

export function ItsPlantCanvas({
  mode,
  block,
  onViewChange,
  onCommit,
  crs,
  busy,
  readOnly,
  focusId,
  selection,
  onSelectionChange,
  picking = false,
  onPick,
  onContext,
  placeKind,
  onPlace,
  extraToolbar,
  ghosts,
}: ItsPlantCanvasProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [layers, setLayers] = useState<CanvasLayers>(() => ({
    ...DEFAULT_CANVAS_LAYERS,
    grid: mode === "placement",
    fields: true,
  }));
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const [legend, setLegend] = useState(true);
  const moved = useRef(false);
  const latest = useRef(block);
  latest.current = block;
  const view = block.view ?? { x: 0, y: 0, zoom: 1 };
  const geo = hasGeo(block);
  const settings = placementSettingsOf(block.placement_settings);
  const metre = blockMetreScale(block);
  const canvasSettings = {
    ...settings,
    step_x: settings.step_x / metre.sx,
    step_y: settings.step_y / metre.sy,
    origin_x: settings.origin_x / metre.sx,
    origin_y: settings.origin_y / metre.sy,
  };
  const trackers = useMemo(() => listTrackers(block), [block]);
  const boxes = itemsOf(block, "string_box");
  const sbs = itemsOf(block, "sectioning_box");
  const skids = itemsOf(block, "its");
  const nodes = itemsOf(block, "node");
  const tables = itemsOf(block, "table");
  const selected = useMemo(() => new Set(selection), [selection]);
  const equipment = useMemo(() => {
    const list: ItsPlacedItem[] = [];
    if (layers.combiners) list.push(...boxes);
    if (layers.sectioning) list.push(...sbs);
    if (layers.skids) list.push(...skids);
    list.push(...nodes);
    return list;
  }, [layers.combiners, layers.sectioning, layers.skids, boxes, sbs, skids, nodes]);

  const clientToWorld = (e: MouseEvent | WheelEvent) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const rect = svg.getBoundingClientRect();
    if (geo) return clientToGeoWorld(e.clientX, e.clientY, rect, view);
    return {
      x: (e.clientX - rect.left - view.x) / view.zoom,
      y: (e.clientY - rect.top - view.y) / view.zoom,
    };
  };

  const setView = (next: Partial<typeof view>) => {
    onViewChange({ ...block, view: { ...view, ...next } });
  };

  const toggleSelect = (ids: string[], additive: boolean) => {
    if (!additive) {
      onSelectionChange(ids);
      return;
    }
    const set = new Set(selection);
    ids.forEach((id) => {
      if (set.has(id)) set.delete(id);
      else set.add(id);
    });
    onSelectionChange([...set]);
  };

  useEffect(() => {
    if (!focusId) return;
    onSelectionChange([focusId]);
    const unit = trackers.find((t) => t.id === focusId);
    const item = block.items.find((i) => i.id === focusId);
    const x = unit ? (unit.x0 + unit.x1) / 2 : item?.x;
    const y = unit ? (unit.y0 + unit.y1) / 2 : item?.y;
    if (x == null || y == null || !svgRef.current) return;
    const rect = svgRef.current.getBoundingClientRect();
    const z = Math.max(view.zoom || 1, geo ? 0.4 : 1);
    if (geo) setView({ x: rect.width / 2 - z * x, y: rect.height / 2 + z * y, zoom: z });
    else setView({ x: rect.width / 2 - z * x, y: rect.height / 2 - z * y, zoom: z });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusId]);

  const hitEquipment = (x: number, y: number): ItsPlacedItem | null => {
    return hitEquipmentAt(x, y, equipment, block, view.zoom || 1);
  };

  const hitTracker = (x: number, y: number): string | null => {
    if (!layers.trackers) return null;
    for (let i = trackers.length - 1; i >= 0; i -= 1) {
      if (trackerHit(trackers[i], x, y)) return trackers[i].id;
    }
    return null;
  };

  const hitsInRect = (x0: number, y0: number, x1: number, y1: number) => {
    const minX = Math.min(x0, x1);
    const maxX = Math.max(x0, x1);
    const minY = Math.min(y0, y1);
    const maxY = Math.max(y0, y1);
    const hits: string[] = [];
    if (layers.trackers) {
      for (const unit of trackers) {
        if (rectHitsTracker(unit, minX, minY, maxX, maxY)) hits.push(unit.id);
      }
    }
    for (const item of equipment) {
      const a = assetAnchor(item, block);
      if (a.x >= minX && a.x <= maxX && a.y >= minY && a.y <= maxY) hits.push(item.id);
    }
    return hits;
  };

  const hitsInLasso = (points: { x: number; y: number }[]) => {
    const hits: string[] = [];
    if (layers.trackers) {
      for (const unit of trackers) {
        const cx = (unit.x0 + unit.x1) / 2;
        const cy = (unit.y0 + unit.y1) / 2;
        if (pointInPolygon(cx, cy, points)) hits.push(unit.id);
      }
    }
    for (const item of equipment) {
      const a = assetAnchor(item, block);
      if (pointInPolygon(a.x, a.y, points)) hits.push(item.id);
    }
    return hits;
  };

  const othersForSnap = (ignore: Set<string>): AssetSnapGeom[] => {
    const geoms: AssetSnapGeom[] = [];
    for (const unit of trackers) {
      if (ignore.has(unit.id)) continue;
      geoms.push({
        cx: (unit.x0 + unit.x1) / 2,
        cy: (unit.y0 + unit.y1) / 2,
        length: unit.x1 - unit.x0,
        width: unit.y1 - unit.y0,
        rotationDeg: unit.rotationDeg,
      });
    }
    for (const item of equipment) {
      if (ignore.has(item.id)) continue;
      const a = assetAnchor(item, block);
      geoms.push({ cx: a.x, cy: a.y, length: 4, width: 4, rotationDeg: item.rotation_deg ?? 0 });
    }
    return geoms;
  };

  const onCanvasMouseDown = (e: MouseEvent<SVGSVGElement>) => {
    if (e.button === 2) return;
    if (e.button === 1) {
      setDrag({ kind: "pan", startX: e.clientX, startY: e.clientY, origX: view.x, origY: view.y });
      return;
    }
    if (e.button !== 0) return;
    moved.current = false;
    const world = clientToWorld(e);
    if (placeKind && onPlace && !readOnly && mode === "placement") {
      const snapped = snapPoint(world.x, world.y, canvasSettings, othersForSnap(new Set()));
      onPlace(snapped.x, snapped.y);
      return;
    }
    const trk = hitTracker(world.x, world.y);
    const eq = hitEquipment(world.x, world.y);
    const id = eq?.id ?? trk;
    const mods = {
      alt: e.altKey,
      shift: e.shiftKey,
      ctrl: e.ctrlKey,
      meta: e.metaKey,
      detail: e.detail,
    };
    if (eq && equipmentPointerAction(mode, mods) === "select-children") {
      e.stopPropagation();
      const kids = descendantTrackerIds(block, eq.id);
      onSelectionChange(kids.length ? kids : [eq.id]);
      return;
    }
    if (e.altKey) {
      setDrag({ kind: "lasso", points: [world] });
      return;
    }
    if (e.shiftKey && !e.ctrlKey && !e.metaKey) {
      setDrag({ kind: "box", x0: world.x, y0: world.y, x1: world.x, y1: world.y });
      return;
    }
    if (picking && id && onPick) {
      e.stopPropagation();
      onPick(id);
      return;
    }
    if (id) {
      const additive = e.ctrlKey || e.metaKey || e.shiftKey;
      const next = additive ? undefined : selected.has(id) ? selection : [id];
      if (next) onSelectionChange(next);
      else toggleSelect([id], true);
      if (mode === "placement" && !readOnly) {
        const ids = additive || selected.has(id) ? (selected.has(id) ? selection : [...selection, id]) : [id];
        setDrag({ kind: "move", ids, startX: world.x, startY: world.y, lastX: world.x, lastY: world.y });
      }
      return;
    }
    if (!e.shiftKey && !e.ctrlKey && !e.metaKey) onSelectionChange([]);
    if (e.shiftKey) setDrag({ kind: "box", x0: world.x, y0: world.y, x1: world.x, y1: world.y });
    else setDrag({ kind: "pan", startX: e.clientX, startY: e.clientY, origX: view.x, origY: view.y });
  };

  const onMouseMove = (e: MouseEvent<SVGSVGElement>) => {
    const world = clientToWorld(e);
    setCursor(world);
    if (!drag) return;
    if (drag.kind === "lasso") {
      setDrag({ kind: "lasso", points: [...drag.points, world] });
      return;
    }
    if (drag.kind === "box") {
      setDrag({ ...drag, x1: world.x, y1: world.y });
      return;
    }
    if (drag.kind === "pan") {
      const dx = e.clientX - drag.startX;
      const dy = e.clientY - drag.startY;
      if (Math.abs(dx) + Math.abs(dy) > 3) moved.current = true;
      setView({ x: drag.origX + dx, y: drag.origY + dy });
      return;
    }
    if (drag.kind === "move" && onCommit) {
      let nx = world.x;
      let ny = world.y;
      const ignore = new Set(drag.ids);
      const primary = drag.ids[0];
      const unit = trackers.find((t) => t.id === primary);
      const item = block.items.find((i) => i.id === primary);
      const px = unit ? (unit.x0 + unit.x1) / 2 : item ? assetAnchor(item, block).x : nx;
      const py = unit ? (unit.y0 + unit.y1) / 2 : item ? assetAnchor(item, block).y : ny;
      const raw = { x: px + (nx - drag.startX), y: py + (ny - drag.startY) };
      const snapped = snapPoint(raw.x, raw.y, canvasSettings, othersForSnap(ignore));
      const ddx = snapped.x - px - (drag.lastX - drag.startX);
      const ddy = snapped.y - py - (drag.lastY - drag.startY);
      if (Math.abs(world.x - drag.startX) + Math.abs(world.y - drag.startY) > 0.2) moved.current = true;
      if (Math.abs(ddx) > 1e-6 || Math.abs(ddy) > 1e-6) {
        onViewChange(translateAssetsCanvas(block, drag.ids, ddx, ddy));
        setDrag({ ...drag, lastX: drag.lastX + ddx, lastY: drag.lastY + ddy });
      }
    }
  };

  const onMouseUp = () => {
    if (drag?.kind === "box") {
      const hits = hitsInRect(drag.x0, drag.y0, drag.x1, drag.y1);
      toggleSelect(hits, true);
    } else if (drag?.kind === "lasso") {
      toggleSelect(hitsInLasso(drag.points), true);
    } else if (drag?.kind === "move" && moved.current && onCommit) {
      onCommit(latest.current);
    }
    setDrag(null);
  };

  const onWheel = (e: WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 0.92 : 1.08;
    const lo = geo ? 0.03 : 0.35;
    const hi = geo ? 40 : 2.4;
    const nextZoom = Math.min(hi, Math.max(lo, view.zoom * factor));
    if (geo && svgRef.current) {
      const rect = svgRef.current.getBoundingClientRect();
      const world = clientToGeoWorld(e.clientX, e.clientY, rect, view);
      setView({
        zoom: nextZoom,
        x: e.clientX - rect.left - nextZoom * world.x,
        y: e.clientY - rect.top + nextZoom * world.y,
      });
      return;
    }
    setView({ zoom: nextZoom });
  };

  const visibleTrackers = useMemo(() => {
    const svg = svgRef.current;
    if (!svg || trackers.length < 250) return trackers;
    const rect = svg.getBoundingClientRect();
    const box = viewWorldBox(view, rect.width, rect.height, geo);
    return trackers.filter((t) => rectsOverlap(t.x0, t.y0, t.x1, t.y1, box.minX, box.minY, box.maxX, box.maxY));
  }, [trackers, view, geo, drag]);

  const worldBox = useMemo(() => {
    const svg = svgRef.current;
    const w = svg?.clientWidth ?? 800;
    const h = svg?.clientHeight ?? 500;
    return viewWorldBox(view, w, h, geo, 80);
  }, [view, geo, drag, block.id]);

  const cursorClass = picking ? "cursor-crosshair" : placeKind ? "cursor-cell" : "cursor-default";

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <Button
          disabled={busy}
          onClick={() => {
            const svg = svgRef.current;
            if (!svg) return;
            const rect = svg.getBoundingClientRect();
            setView(fitAnyView(block, rect.width, rect.height));
          }}
        >
          Fit
        </Button>
        {(
          [
            ["trackers", "Trackers"],
            ["fields", "Fields"],
            ["combiners", "CB"],
            ["sectioning", "SB"],
            ["skids", "ITS"],
            ["connections", "Links"],
            ["grid", "Grid"],
          ] as const
        ).map(([key, label]) => (
          <Button
            key={key}
            variant={layers[key] ? "primary" : "ghost"}
            onClick={() => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
          >
            {label}
          </Button>
        ))}
        <Button variant={legend ? "primary" : "ghost"} onClick={() => setLegend((v) => !v)}>
          Legend
        </Button>
        {extraToolbar}
        <span className="text-[11px] text-muted">
          {picking
            ? "Click a parent · Esc cancels"
            : "Drag a box to move it · Double-click or Alt-click a CB/SB to select its trackers · Shift-drag box · Alt-drag empty lasso"}
        </span>
      </div>
      <div className="relative min-h-0 flex-1">
        <svg
          ref={svgRef}
          className={`h-full w-full touch-none bg-ink ${cursorClass}`}
          onMouseDown={onCanvasMouseDown}
          onMouseMove={onMouseMove}
          onMouseUp={onMouseUp}
          onMouseLeave={() => {
            setCursor(null);
            onMouseUp();
          }}
          onWheel={onWheel}
          onContextMenu={(e) => {
            e.preventDefault();
            const world = clientToWorld(e);
            const eq = hitEquipment(world.x, world.y);
            const trk = hitTracker(world.x, world.y);
            const id = eq?.id ?? trk;
            if (id && !selected.has(id)) onSelectionChange([id]);
            onContext?.({ x: e.clientX, y: e.clientY, id });
          }}
        >
          <g
            transform={
              geo
                ? `translate(${view.x} ${view.y}) scale(${view.zoom}) scale(1,-1)`
                : `translate(${view.x} ${view.y}) scale(${view.zoom})`
            }
          >
            {layers.grid ? <MagnetGrid settings={canvasSettings} box={worldBox} zoom={view.zoom || 1} /> : null}
            {geo ? <GeoBoundary ring={block.geo_boundary ?? []} /> : null}
            {layers.fields ? <FieldOutlines tables={tables} trackers={trackers} geo={geo} /> : null}
            {layers.connections ? <ConnectionLines block={block} zoom={view.zoom || 1} geo={geo} /> : null}
            {layers.trackers ? (
              <TrackerMarks
                trackers={visibleTrackers}
                block={block}
                selected={selected}
                zoom={view.zoom || 1}
                geo={geo}
                onDown={(e, id) => {
                  e.stopPropagation();
                  if (picking && onPick) {
                    onPick(id);
                    return;
                  }
                  const additive = e.shiftKey || e.ctrlKey || e.metaKey;
                  if (!additive) onSelectionChange(selected.has(id) ? selection : [id]);
                  else toggleSelect([id], true);
                  if (mode === "placement" && !readOnly) {
                    const ids = selected.has(id) ? selection : [id];
                    const world = clientToWorld(e);
                    setDrag({ kind: "move", ids: additive ? [...new Set([...selection, id])] : ids, startX: world.x, startY: world.y, lastX: world.x, lastY: world.y });
                  }
                }}
              />
            ) : null}
            <EquipmentMarks
              items={equipment}
              block={block}
              selected={selected}
              zoom={view.zoom || 1}
              geo={geo}
              onDown={(e, item) => {
                e.stopPropagation();
                if (picking && onPick) {
                  onPick(item.id);
                  return;
                }
                const mods = {
                  alt: e.altKey,
                  shift: e.shiftKey,
                  ctrl: e.ctrlKey,
                  meta: e.metaKey,
                  detail: e.detail,
                };
                if (equipmentPointerAction(mode, mods) === "select-children") {
                  const kids = descendantTrackerIds(block, item.id);
                  onSelectionChange(kids.length ? kids : [item.id]);
                  return;
                }
                const additive = e.shiftKey || e.ctrlKey || e.metaKey;
                if (!additive) onSelectionChange(selected.has(item.id) ? selection : [item.id]);
                else toggleSelect([item.id], true);
                if (mode === "placement" && !readOnly) {
                  const world = clientToWorld(e);
                  const ids = selected.has(item.id) ? selection : [item.id];
                  setDrag({
                    kind: "move",
                    ids: additive ? [...new Set([...selection, item.id])] : ids,
                    startX: world.x,
                    startY: world.y,
                    lastX: world.x,
                    lastY: world.y,
                  });
                }
              }}
            />
            {ghosts?.length ? <ArrangeGhosts poses={ghosts} /> : null}
            {drag?.kind === "box" ? (
              <rect
                x={Math.min(drag.x0, drag.x1)}
                y={Math.min(drag.y0, drag.y1)}
                width={Math.abs(drag.x1 - drag.x0)}
                height={Math.abs(drag.y1 - drag.y0)}
                fill="#3dcc8c22"
                stroke="#3dcc8c"
                strokeDasharray="4 3"
              />
            ) : null}
            {drag?.kind === "lasso" && drag.points.length > 1 ? (
              <polyline
                fill="#3dcc8c18"
                stroke="#3dcc8c"
                strokeDasharray="4 3"
                points={drag.points.map((p) => `${p.x},${p.y}`).join(" ")}
              />
            ) : null}
          </g>
        </svg>
        <GeoHud view={view} crs={crs} cursor={cursor} block={block} trackerCount={trackers.length} />
        <NorthIndicator />
        {legend ? <CanvasLegend /> : null}
        {picking ? (
          <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-md border border-accent bg-panel px-3 py-1 text-[12px] text-accent">
            Pick a parent on the canvas
          </div>
        ) : null}
      </div>
    </div>
  );
}

