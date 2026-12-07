import type { MouseEvent } from "react";
import type { GeoTracker, ItsPlacedItem, ItsPvBlock, LayoutView, PlantCrs } from "../types/project";
import { crsLabel, equipmentScreenSize, niceScale } from "../lib/geo";
import { ITS_KIND_COLOR } from "../lib/itsKinds";

export function GeoTrackers({
  trackers,
  selectedId,
  selectedIds,
  fillOf,
  strokeOf,
  onTrackerDown,
}: {
  trackers: GeoTracker[];
  selectedId?: string | null;
  selectedIds?: Set<string>;
  fillOf?: (id: string) => string;
  strokeOf?: (id: string) => string;
  onTrackerDown?: (e: MouseEvent, tracker: GeoTracker) => void;
}) {
  return (
    <>
      {trackers.map((t) => {
        const selected = selectedIds?.has(t.id) || selectedId === t.id;
        return (
          <g
            key={t.id}
            transform={`translate(${t.x} ${t.y}) rotate(${t.rotation_deg})`}
            className="cursor-pointer"
            onMouseDown={(e) => onTrackerDown?.(e, t)}
          >
            <rect
              x={-t.width_m / 2}
              y={-t.length_m / 2}
              width={t.width_m}
              height={t.length_m}
              rx={Math.min(0.4, t.width_m / 6)}
              fill={fillOf?.(t.id) ?? "#2a6b4c"}
              stroke={strokeOf?.(t.id) ?? (selected ? "#3dcc8c" : ITS_KIND_COLOR.table)}
              strokeWidth={selected ? 0.4 : 0.18}
            />
          </g>
        );
      })}
    </>
  );
}

export function GeoBoundary({ ring }: { ring: { x: number; y: number }[] }) {
  if (ring.length < 3) return null;
  return (
    <polygon
      points={ring.map((p) => `${p.x},${p.y}`).join(" ")}
      fill="#3dcc8c12"
      stroke="#3dcc8c55"
      strokeWidth={0.4}
    />
  );
}

export function GeoEquipment({
  item,
  zoom,
  selected,
  label,
  sub,
  fill,
  stroke,
  onMouseDown,
}: {
  item: ItsPlacedItem;
  zoom: number;
  selected?: boolean;
  label: string;
  sub: string;
  fill: string;
  stroke: string;
  onMouseDown: (e: MouseEvent) => void;
}) {
  const { w, h } = equipmentScreenSize(item.kind, zoom);
  const fs = 11 / zoom;
  const rot = item.rotation_deg ?? 0;
  return (
    <g transform={`translate(${item.x} ${item.y}) rotate(${rot})`} className="cursor-pointer" onMouseDown={onMouseDown}>
      <g transform="scale(1,-1)">
        <rect x={-w / 2} y={-h / 2} width={w} height={h} rx={4 / zoom} fill={fill} stroke={stroke} strokeWidth={(selected ? 2 : 1) / zoom} />
        <text x={-w / 2 + 4 / zoom} y={-2 / zoom} fill="#e8eaef" fontSize={fs}>
          {label}
        </text>
        <text x={-w / 2 + 4 / zoom} y={h / 2 - 6 / zoom} fill="#8b93a7" fontSize={fs * 0.85}>
          {sub}
        </text>
      </g>
    </g>
  );
}

export function GeoHud({
  view,
  crs,
  cursor,
  block,
  trackerCount,
}: {
  view: LayoutView;
  crs?: PlantCrs | null;
  cursor: { x: number; y: number } | null;
  block: ItsPvBlock;
  trackerCount?: number;
}) {
  const metresPerPx = 1 / Math.max(view.zoom, 0.0001);
  const bar = niceScale(metresPerPx);
  const n = trackerCount ?? block.geo_trackers?.length ?? 0;
  const north = Boolean(block.geo_trackers?.length);
  return (
    <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between px-3 py-2 text-[11px] text-muted">
      <div className="flex items-center gap-2">
        <div className="h-0.5 bg-accent" style={{ width: bar.px }} />
        <span>{bar.metres >= 1000 ? `${bar.metres / 1000} km` : `${bar.metres} m`}</span>
        <span className="text-muted/80">
          {north ? "N ↑ · " : ""}
          {n} trackers
        </span>
      </div>
      <span>{cursor ? crsLabel(crs, cursor) : "Wheel zoom · drag pan · Fit"}</span>
    </div>
  );
}
