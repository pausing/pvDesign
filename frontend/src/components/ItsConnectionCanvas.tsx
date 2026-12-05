import { useMemo, useRef, useState, type MouseEvent, type WheelEvent } from "react";
import { Button } from "./ui";
import { GeoBoundary, GeoEquipment, GeoHud, GeoTrackers } from "./GeoCanvasLayer";
import { firstSpec, itemsOf, specById, stringsForTable } from "../lib/itsDesign";
import { clientToGeoWorld, fitGeoView, hasGeo } from "../lib/geo";
import { ITS_KIND_COLOR } from "../lib/itsKinds";
import {
  assignChildrenToParent,
  assetAnchor,
  capacityOf,
  childrenOf,
  connectionLevels,
  connectionOverlays,
  instancesForLevel,
  levelOfInstance,
  parentColor,
  parentOfMap,
  subtreeCurrent,
  trackerEndsForString,
} from "../lib/itsConnections";
import type { ItsElectricalLevel, ItsPlacedItem, ItsPvBlock, PlantCrs } from "../types/project";

type Drag =
  | { kind: "pan"; startX: number; startY: number; origX: number; origY: number }
  | { kind: "item"; id: string; startX: number; startY: number; origX: number; origY: number }
  | { kind: "lasso"; x0: number; y0: number; x1: number; y1: number };

export function ItsConnectionCanvas({
  block,
  onChange,
  onAutoAssign,
  onOptimize,
  onImportDxf,
  crs,
  busy,
  readOnly,
}: {
  block: ItsPvBlock;
  onChange: (next: ItsPvBlock) => void;
  onAutoAssign: (levelId: string | null) => void;
  onOptimize?: () => void;
  onImportDxf?: () => void;
  crs?: PlantCrs | null;
  busy?: boolean;
  readOnly?: boolean;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [selection, setSelection] = useState<string[]>([]);
  const [drag, setDrag] = useState<Drag | null>(null);
  const moved = useRef(false);
  const view = block.view ?? { x: 0, y: 0, zoom: 1 };
  const geo = hasGeo(block);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const tables = itemsOf(block, "table");
  const boxes = itemsOf(block, "string_box");
  const sbs = itemsOf(block, "sectioning_box");
  const skids = itemsOf(block, "its");
  const nodes = itemsOf(block, "node");
  const overlays = useMemo(() => connectionOverlays(block), [block]);
  const stack = connectionLevels(block);
  const parentOf = parentOfMap(block);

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
    onChange({ ...block, view: { ...view, ...next } });
  };

  const toggleSelect = (ids: string[], additive: boolean) => {
    setSelection((prev) => {
      if (!additive) return ids;
      const set = new Set(prev);
      ids.forEach((id) => {
        if (set.has(id)) set.delete(id);
        else set.add(id);
      });
      return [...set];
    });
  };

  const stringsInRect = (x0: number, y0: number, x1: number, y1: number) => {
    const minX = Math.min(x0, x1);
    const maxX = Math.max(x0, x1);
    const minY = Math.min(y0, y1);
    const maxY = Math.max(y0, y1);
    const hits: string[] = [];
    for (const string of block.strings) {
      const { left } = trackerEndsForString(block, string);
      const x = string.start_x ?? left.x;
      const y = string.start_y ?? left.y;
      if (x >= minX && x <= maxX && y >= minY && y <= maxY) hits.push(string.id);
    }
    for (const item of [...boxes, ...sbs, ...skids, ...nodes]) {
      const a = assetAnchor(item);
      if (a.x >= minX && a.x <= maxX && a.y >= minY && a.y <= maxY) hits.push(item.id);
    }
    return hits;
  };

  const connectTo = (parent: ItsPlacedItem) => {
    if (!selection.length) {
      toggleSelect([parent.id], false);
      return;
    }
    const parentLevel = levelOfInstance(block, parent.id);
    const children = selection.filter((id) => {
      const childLevel = levelOfInstance(block, id);
      if (!childLevel || !parentLevel) return false;
      const ci = stack.findIndex((l) => l.id === childLevel.id);
      const pi = stack.findIndex((l) => l.id === parentLevel.id);
      return ci >= 0 && pi === ci + 1;
    });
    if (!children.length) {
      toggleSelect([parent.id], false);
      return;
    }
    onChange(assignChildrenToParent(block, children, parent.id));
    setSelection([]);
  };

  const onCanvasMouseDown = (e: MouseEvent<SVGSVGElement>) => {
    if (readOnly) return;
    if (e.button !== 0) return;
    moved.current = false;
    const world = clientToWorld(e);
    if (e.shiftKey) {
      setDrag({ kind: "lasso", x0: world.x, y0: world.y, x1: world.x, y1: world.y });
      return;
    }
    if (!e.shiftKey) setSelection([]);
    setDrag({ kind: "pan", startX: e.clientX, startY: e.clientY, origX: view.x, origY: view.y });
  };

  const onItemMouseDown = (e: MouseEvent, item: ItsPlacedItem) => {
    e.stopPropagation();
    if (readOnly) return;
    moved.current = false;
    if (e.shiftKey) {
      toggleSelect([item.id], true);
      return;
    }
    connectTo(item);
    setDrag({ kind: "item", id: item.id, startX: e.clientX, startY: e.clientY, origX: item.x, origY: item.y });
  };

  const onMouseMove = (e: MouseEvent<SVGSVGElement>) => {
    if (!drag) return;
    if (drag.kind === "lasso") {
      const world = clientToWorld(e);
      setDrag({ ...drag, x1: world.x, y1: world.y });
      return;
    }
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved.current = true;
    if (drag.kind === "pan") setView({ x: drag.origX + dx, y: drag.origY + dy });
    else {
      onChange({
        ...block,
        items: block.items.map((item) =>
          item.id === drag.id ? { ...item, x: drag.origX + dx / view.zoom, y: drag.origY + dy / view.zoom } : item,
        ),
      });
    }
  };

  const onMouseUp = () => {
    if (drag?.kind === "lasso") {
      const hits = stringsInRect(drag.x0, drag.y0, drag.x1, drag.y1);
      toggleSelect(hits, true);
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

  const overloaded = (item: ItsPlacedItem) => {
    const cap = capacityOf(block, item);
    const used = childrenOf(block, item.id).length;
    const amps = subtreeCurrent(block, item.id);
    return (cap.inputs != null && used > cap.inputs) || (cap.current != null && amps > cap.current);
  };

  const orphan = (id: string, level: ItsElectricalLevel | null) => {
    if (!level) return false;
    const idx = stack.findIndex((l) => l.id === level.id);
    if (idx < 0 || idx === stack.length - 1) return false;
    const parentIds = new Set(instancesForLevel(block, stack[idx + 1]).map((i) => i.id));
    return !parentIds.has(parentOf[id] ?? "");
  };

  const stringDot = (stringId: string) => {
    const string = block.strings.find((s) => s.id === stringId);
    if (!string) return null;
    const { left } = trackerEndsForString(block, string);
    return { x: string.start_x ?? left.x, y: string.start_y ?? left.y, orphan: orphan(string.id, stack[0] ?? null) };
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <Button variant="primary" disabled={busy || readOnly} onClick={() => onAutoAssign(null)}>
          Auto-assign nearest
        </Button>
        {onOptimize ? (
          <Button disabled={busy} onClick={onOptimize}>
            Optimize
          </Button>
        ) : null}
        {onImportDxf ? (
          <Button disabled={busy} onClick={onImportDxf}>
            Import DXF
          </Button>
        ) : null}
        {geo ? (
          <Button
            disabled={busy}
            onClick={() => {
              const svg = svgRef.current;
              if (!svg) return;
              const rect = svg.getBoundingClientRect();
              setView(fitGeoView(block, rect.width, rect.height));
            }}
          >
            Fit to extents
          </Button>
        ) : null}
        {stack.slice(0, -1).map((level) => (
          <Button key={level.id} disabled={busy || readOnly} onClick={() => onAutoAssign(level.id)}>
            Auto {level.label}
          </Button>
        ))}
        <span className="text-[11px] text-muted">
          Click or shift-click strings, then click a parent. Shift-drag to lasso. Lines are Manhattan, colored by parent.
        </span>
      </div>
      <div className="relative min-h-0 flex-1">
        <svg
          ref={svgRef}
          className="h-full w-full touch-none bg-ink"
          onMouseDown={onCanvasMouseDown}
            onMouseMove={(e) => {
              setCursor(clientToWorld(e));
              onMouseMove(e);
            }}
            onMouseUp={onMouseUp}
            onMouseLeave={() => {
              setCursor(null);
              onMouseUp();
            }}
            onWheel={onWheel}
          >
          <g
            transform={
              geo
                ? `translate(${view.x} ${view.y}) scale(${view.zoom}) scale(1,-1)`
                : `translate(${view.x} ${view.y}) scale(${view.zoom})`
            }
          >
            {geo ? <GeoBoundary ring={block.geo_boundary ?? []} /> : null}
            {geo ? (
              <GeoTrackers
                trackers={block.geo_trackers ?? []}
                onTrackerDown={(e, tracker) => {
                  e.stopPropagation();
                  const ids = block.strings.filter((s) => s.table_id === tracker.id).map((s) => s.id);
                  toggleSelect(ids, e.shiftKey);
                }}
              />
            ) : null}
            {overlays.map((line) => (
              <polyline
                key={`${line.fromId}-${line.toId}`}
                fill="none"
                stroke={parentColor(line.parentId)}
                strokeWidth={geo ? Math.max(0.25, 1.4 / view.zoom) : 1.4}
                opacity={0.85}
                points={line.points.map((p) => `${p.x},${p.y}`).join(" ")}
              />
            ))}
            {geo
              ? null
              : tables.map((table) => {
              const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
              const w = 28 * table.tables_per_row;
              const h = 18 * table.rows;
              return (
                <g
                  key={table.id}
                  transform={`translate(${table.x} ${table.y})`}
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    const ids = block.strings.filter((s) => s.table_id === table.id).map((s) => s.id);
                    toggleSelect(ids, e.shiftKey);
                  }}
                  className="cursor-pointer"
                >
                  <rect width={w} height={h} rx={4} fill="#163326" stroke={ITS_KIND_COLOR.table} />
                  {Array.from({ length: table.rows }).map((_, r) =>
                    Array.from({ length: table.tables_per_row }).map((__, c) => (
                      <rect key={`${r}-${c}`} x={3 + c * 28} y={3 + r * 18} width={22} height={12} rx={1} fill="#2a6b4c" />
                    )),
                  )}
                  <text x={4} y={h + 12} fill="#8b93a7" fontSize={10}>
                    {table.name} · {stringsForTable(table, tracker)} str
                  </text>
                </g>
              );
            })}
            {block.strings.map((string) => {
              const dot = stringDot(string.id);
              if (!dot) return null;
              const selected = selection.includes(string.id);
              return (
                <circle
                  key={string.id}
                  cx={dot.x}
                  cy={dot.y}
                  r={geo ? (selected ? 1.6 : 1.1) : selected ? 4.5 : 3}
                  fill={dot.orphan ? "#e05a5a" : selected ? "#3dcc8c" : "#a3e635"}
                  stroke={selected ? "#e8eaef" : "none"}
                  className="cursor-pointer"
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    toggleSelect([string.id], e.shiftKey);
                  }}
                />
              );
            })}
            {[...boxes, ...sbs, ...skids, ...nodes].map((item) => {
              const selected = selection.includes(item.id);
              const over = overloaded(item);
              const isOrphan = orphan(item.id, levelOfInstance(block, item.id));
              const w = item.kind === "its" ? 96 : item.kind === "sectioning_box" ? 78 : 70;
              const h = item.kind === "its" ? 52 : 40;
              const fill = over ? "#3d1c1c" : item.kind === "its" ? "#3d3216" : item.kind === "sectioning_box" ? "#2a1b3d" : "#1b2a3d";
              const stroke = selected ? "#3dcc8c" : over || isOrphan ? "#e05a5a" : ITS_KIND_COLOR[item.kind];
              const cap = capacityOf(block, item);
              const used = childrenOf(block, item.id).length;
              if (geo) {
                return (
                  <GeoEquipment
                    key={item.id}
                    item={item}
                    zoom={view.zoom}
                    selected={selected}
                    label={item.name}
                    sub={`${used}/${cap.inputs ?? "∞"}`}
                    fill={fill}
                    stroke={stroke}
                    onMouseDown={(e) => onItemMouseDown(e, item)}
                  />
                );
              }
              return (
                <g
                  key={item.id}
                  transform={`translate(${item.x} ${item.y})`}
                  onMouseDown={(e) => onItemMouseDown(e, item)}
                  className="cursor-pointer"
                >
                  <rect width={w} height={h} rx={4} fill={fill} stroke={stroke} strokeWidth={selected ? 2 : 1} />
                  <text x={6} y={14} fill="#e8eaef" fontSize={10}>
                    {item.name}
                  </text>
                  <text x={6} y={26} fill="#8b93a7" fontSize={9}>
                    {used}/{cap.inputs ?? "∞"} in
                  </text>
                  <text x={6} y={36} fill="#8b93a7" fontSize={8}>
                    {cap.current != null ? `${subtreeCurrent(block, item.id).toFixed(0)}/${cap.current} A` : ""}
                  </text>
                </g>
              );
            })}
            {drag?.kind === "lasso" ? (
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
          </g>
        </svg>
        {geo ? <GeoHud view={view} crs={crs} cursor={cursor} block={block} /> : null}
      </div>
    </div>
  );
}
