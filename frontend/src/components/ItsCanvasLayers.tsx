import type { MouseEvent } from "react";
import type { ItsPlacedItem, ItsPlacementSettings, ItsPvBlock } from "../types/project";
import { equipmentScreenSize } from "../lib/geo";
import { equipmentHitSize } from "../lib/itsPointer";
import {
  assetAnchor,
  capacityOf,
  childrenOf,
  connectionOverlays,
  parentColor,
  subtreeCurrent,
} from "../lib/itsConnections";
import { ITS_KIND_COLOR } from "../lib/itsKinds";
import { mixHex, trackerCb, trackerFillColor, trackerSplit, type TrackerUnit } from "../lib/itsTrackers";
import { worldToGrid } from "../lib/itsSnap";

export type CanvasLayers = {
  trackers: boolean;
  fields: boolean;
  combiners: boolean;
  sectioning: boolean;
  skids: boolean;
  connections: boolean;
  grid: boolean;
};

export const DEFAULT_CANVAS_LAYERS: CanvasLayers = {
  trackers: true,
  fields: true,
  combiners: true,
  sectioning: true,
  skids: true,
  connections: true,
  grid: false,
};

export function FieldOutlines({
  tables,
  trackers,
  geo,
}: {
  tables: ItsPlacedItem[];
  trackers: TrackerUnit[];
  geo: boolean;
}) {
  if (geo) {
    const groups = new Map<string, TrackerUnit[]>();
    for (const unit of trackers) {
      const list = groups.get(unit.fieldId) ?? [];
      list.push(unit);
      groups.set(unit.fieldId, list);
    }
    return (
      <>
        {[...groups.entries()].map(([id, units]) => {
          const xs = units.flatMap((u) => [u.x0, u.x1]);
          const ys = units.flatMap((u) => [u.y0, u.y1]);
          const minX = Math.min(...xs);
          const minY = Math.min(...ys);
          return (
            <rect
              key={id}
              x={minX}
              y={minY}
              width={Math.max(Math.max(...xs) - minX, 0.5)}
              height={Math.max(Math.max(...ys) - minY, 0.5)}
              fill="none"
              stroke="#3dcc8c33"
              strokeWidth={0.35}
            />
          );
        })}
      </>
    );
  }
  return (
    <>
      {tables.map((table) => {
        const w = 18 * table.tables_per_row;
        const h = 28 * table.rows;
        return (
          <rect
            key={table.id}
            x={table.x}
            y={table.y}
            width={w}
            height={h}
            fill="none"
            stroke="#2a6b4c55"
            strokeWidth={1}
          />
        );
      })}
    </>
  );
}

export function ArrangeGhosts({
  poses,
}: {
  poses: { x: number; y: number; rotation: number; w: number; h: number }[];
}) {
  return (
    <>
      {poses.map((p, i) => (
        <g key={`ghost-${i}`} transform={`translate(${p.x} ${p.y}) rotate(${p.rotation})`} pointerEvents="none">
          <rect
            x={-p.w / 2}
            y={-p.h / 2}
            width={p.w}
            height={p.h}
            fill="#3dcc8c22"
            stroke="#3dcc8c"
            strokeDasharray="3 2"
            strokeWidth={0.6}
          />
        </g>
      ))}
    </>
  );
}

export function TrackerMarks({
  trackers,
  block,
  selected,
  zoom,
  geo,
  onDown,
}: {
  trackers: TrackerUnit[];
  block: ItsPvBlock;
  selected: Set<string>;
  zoom: number;
  geo: boolean;
  onDown: (e: MouseEvent, id: string) => void;
}) {
  const sw = geo ? Math.max(0.12, 0.9 / zoom) : 0.7;
  return (
    <>
      {trackers.map((unit) => {
        const picked = selected.has(unit.id);
        const cb = trackerCb(block, unit);
        const split = trackerSplit(block, unit);
        const fill = trackerFillColor(cb, split, !cb);
        const stroke = picked ? "#e8eaef" : !cb || split ? "#e05a5a" : mixHex("#0c0e12", parentColor(cb), 0.85);
        const cx = (unit.x0 + unit.x1) / 2;
        const cy = (unit.y0 + unit.y1) / 2;
        const w = unit.x1 - unit.x0;
        const h = unit.y1 - unit.y0;
        return (
          <g
            key={unit.id}
            transform={`translate(${cx} ${cy}) rotate(${unit.rotationDeg})`}
            className="cursor-pointer"
            onMouseDown={(e) => onDown(e, unit.id)}
          >
            <rect
              x={-w / 2}
              y={-h / 2}
              width={w}
              height={h}
              rx={geo ? Math.min(0.4, h / 6) : 1}
              fill={fill}
              stroke={stroke}
              strokeWidth={picked ? sw * 2 : sw}
              strokeDasharray={!cb ? (geo ? "0.8 0.5" : "3 2") : undefined}
            />
          </g>
        );
      })}
    </>
  );
}

function symbolPath(kind: ItsPlacedItem["kind"], w: number, h: number): string {
  if (kind === "its") {
    return `M ${-w / 2} ${h / 6} L ${-w / 2} ${h / 2} L ${w / 2} ${h / 2} L ${w / 2} ${h / 6} L ${w / 6} ${h / 6} L ${w / 6} ${-h / 2} L ${-w / 6} ${-h / 2} L ${-w / 6} ${h / 6} Z`;
  }
  if (kind === "sectioning_box") {
    return `M 0 ${-h / 2} L ${w / 2} 0 L 0 ${h / 2} L ${-w / 2} 0 Z`;
  }
  return `M ${-w / 2} ${-h / 2} L ${w / 2} ${-h / 2} L ${w / 2} ${h / 2} L ${-w / 2} ${h / 2} Z`;
}

export function EquipmentMarks({
  items,
  block,
  selected,
  zoom,
  geo,
  onDown,
}: {
  items: ItsPlacedItem[];
  block: ItsPvBlock;
  selected: Set<string>;
  zoom: number;
  geo: boolean;
  onDown: (e: MouseEvent, item: ItsPlacedItem) => void;
}) {
  return (
    <>
      {items.map((item) => {
        const picked = selected.has(item.id);
        const cap = capacityOf(block, item);
        const used = childrenOf(block, item.id).length;
        const over =
          (cap.inputs != null && used > cap.inputs) ||
          (cap.current != null && subtreeCurrent(block, item.id) > cap.current);
        const fill =
          over ? "#3d1c1c" : item.kind === "its" ? "#3d3216" : item.kind === "sectioning_box" ? "#2a1b3d" : "#1b2a3d";
        const stroke = picked
          ? "#3dcc8c"
          : over
            ? "#e05a5a"
            : item.kind === "string_box"
              ? parentColor(item.id)
              : ITS_KIND_COLOR[item.kind];
        const label = item.kind === "its" ? "ITS" : item.kind === "sectioning_box" ? "SB" : "CB";
        if (geo) {
          const { w, h } = equipmentScreenSize(item.kind, zoom, block);
          const hit = equipmentHitSize(item.kind, zoom, block);
          const fs = 11 / zoom;
          const rot = item.rotation_deg ?? 0;
          return (
            <g
              key={item.id}
              transform={`translate(${item.x} ${item.y}) rotate(${rot})`}
              className="cursor-pointer"
              onMouseDown={(e) => onDown(e, item)}
              onDoubleClick={(e) => onDown(e, item)}
            >
              <g transform="scale(1,-1)">
                <rect x={-hit.w / 2} y={-hit.h / 2} width={hit.w} height={hit.h} fill="transparent" />
                <path d={symbolPath(item.kind, w, h)} fill={fill} stroke={stroke} strokeWidth={(picked ? 2 : 1.2) / zoom} />
                <text x={0} y={-2 / zoom} textAnchor="middle" fill="#e8eaef" fontSize={fs}>
                  {item.name}
                </text>
                <text x={0} y={h / 2 - 5 / zoom} textAnchor="middle" fill="#8b93a7" fontSize={fs * 0.8}>
                  {label} · {used}/{cap.inputs ?? "∞"}
                </text>
              </g>
            </g>
          );
        }
        const { w, h } = equipmentScreenSize(item.kind, zoom, block);
        const hit = equipmentHitSize(item.kind, zoom, block);
        const ax = assetAnchor(item, block);
        return (
          <g
            key={item.id}
            transform={`translate(${ax.x} ${ax.y}) rotate(${item.rotation_deg ?? 0})`}
            className="cursor-pointer"
            onMouseDown={(e) => onDown(e, item)}
            onDoubleClick={(e) => onDown(e, item)}
          >
            <rect x={-hit.w / 2} y={-hit.h / 2} width={hit.w} height={hit.h} fill="transparent" />
            <path d={symbolPath(item.kind, w, h)} fill={fill} stroke={stroke} strokeWidth={picked ? 2 : 1} />
            <text x={0} y={-Math.max(2, h * 0.08)} textAnchor="middle" fill="#e8eaef" fontSize={Math.max(3, Math.min(10, h * 0.35))}>
              {item.name}
            </text>
            <text x={0} y={Math.max(4, h * 0.28)} textAnchor="middle" fill="#8b93a7" fontSize={Math.max(2.5, Math.min(9, h * 0.28))}>
              {label} · {used}/{cap.inputs ?? "∞"}
            </text>
          </g>
        );
      })}
    </>
  );
}

export function ConnectionLines({
  block,
  zoom,
  geo,
}: {
  block: ItsPvBlock;
  zoom: number;
  geo: boolean;
}) {
  const overlays = connectionOverlays(block);
  const sw = geo ? Math.max(0.25, 1.4 / zoom) : 1.4;
  return (
    <>
      {overlays.map((line, i) => (
        <polyline
          key={`${line.fromId}-${line.toId}-${i}`}
          fill="none"
          stroke={parentColor(line.parentId)}
          strokeWidth={sw}
          opacity={0.85}
          points={line.points.map((p) => `${p.x},${p.y}`).join(" ")}
        />
      ))}
    </>
  );
}

export function MagnetGrid({
  settings,
  box,
  zoom,
}: {
  settings: ItsPlacementSettings;
  box: { minX: number; minY: number; maxX: number; maxY: number };
  zoom: number;
}) {
  if (!settings.show_grid) return null;
  const sx = settings.step_x || 1;
  const sy = settings.step_y || 1;
  const minPx = 10;
  const skipX = Math.max(1, Math.ceil(minPx / (sx * zoom)));
  const skipY = Math.max(1, Math.ceil(minPx / (sy * zoom)));
  const stepX = sx * skipX;
  const stepY = sy * skipY;
  const corners = [
    [box.minX, box.minY],
    [box.maxX, box.minY],
    [box.minX, box.maxY],
    [box.maxX, box.maxY],
  ].map(([x, y]) => worldToGrid(x, y, settings.origin_x, settings.origin_y, settings.rotation_deg));
  const gMinX = Math.min(...corners.map((c) => c.x));
  const gMaxX = Math.max(...corners.map((c) => c.x));
  const gMinY = Math.min(...corners.map((c) => c.y));
  const gMaxY = Math.max(...corners.map((c) => c.y));
  const lines: { x1: number; y1: number; x2: number; y2: number }[] = [];
  const startX = Math.floor(gMinX / stepX) * stepX;
  const startY = Math.floor(gMinY / stepY) * stepY;
  const rad = (settings.rotation_deg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  const toWorld = (gx: number, gy: number) => ({
    x: settings.origin_x + gx * c - gy * s,
    y: settings.origin_y + gx * s + gy * c,
  });
  for (let gx = startX; gx <= gMaxX + 1e-6; gx += stepX) {
    const a = toWorld(gx, gMinY);
    const b = toWorld(gx, gMaxY);
    lines.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y });
  }
  for (let gy = startY; gy <= gMaxY + 1e-6; gy += stepY) {
    const a = toWorld(gMinX, gy);
    const b = toWorld(gMaxX, gy);
    lines.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y });
  }
  if (lines.length > 400) return null;
  return (
    <g pointerEvents="none">
      {lines.map((ln, i) => (
        <line key={i} {...ln} stroke="#3dcc8c22" strokeWidth={1 / Math.max(zoom, 0.2)} />
      ))}
    </g>
  );
}

export function CanvasLegend() {
  return (
    <div className="pointer-events-none absolute right-3 top-3 space-y-1 rounded-md border border-line bg-panel/90 px-2 py-1.5 text-[10px] text-muted">
      <div className="flex items-center gap-1.5">
        <span className="inline-block h-2 w-3 rounded-sm bg-[#2a6b4c]" /> Trackers (by parent)
      </div>
      <div className="flex items-center gap-1.5">
        <span className="inline-block h-2 w-2 bg-[#60a5fa]" /> Combiner (CB)
      </div>
      <div className="flex items-center gap-1.5">
        <span className="inline-block h-2 w-2 rotate-45 bg-[#a78bfa]" /> Sectioning (SB)
      </div>
      <div className="flex items-center gap-1.5">
        <span className="inline-block h-2 w-3 bg-[#fbbf24]" /> ITS skid
      </div>
      <div className="flex items-center gap-1.5">
        <span className="inline-block h-0.5 w-4 bg-[#34d399]" /> Child → parent
      </div>
    </div>
  );
}
