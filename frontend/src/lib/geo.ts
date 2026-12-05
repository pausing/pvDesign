import type { GeoTracker, ItsPlacedItem, ItsPvBlock, ItsString, LayoutView, PlantCrs } from "../types/project";

export function hasGeo(block: ItsPvBlock | null | undefined): boolean {
  return Boolean(block?.geo_trackers && block.geo_trackers.length);
}

export function geoAxisEnds(tracker: GeoTracker): { left: { x: number; y: number }; right: { x: number; y: number } } {
  const half = Math.max(tracker.length_m, 0) / 2;
  const rad = (tracker.rotation_deg * Math.PI) / 180;
  const dx = Math.cos(rad) * half;
  const dy = Math.sin(rad) * half;
  return {
    left: { x: tracker.x - dx, y: tracker.y - dy },
    right: { x: tracker.x + dx, y: tracker.y + dy },
  };
}

export function geoBBox(block: ItsPvBlock): { minX: number; minY: number; maxX: number; maxY: number } {
  const xs: number[] = [];
  const ys: number[] = [];
  for (const t of block.geo_trackers ?? []) {
    const hl = t.length_m / 2;
    const hw = t.width_m / 2;
    const rad = (t.rotation_deg * Math.PI) / 180;
    const c = Math.cos(rad);
    const s = Math.sin(rad);
    for (const sx of [-hl, hl]) {
      for (const sy of [-hw, hw]) {
        xs.push(t.x + sx * c - sy * s);
        ys.push(t.y + sx * s + sy * c);
      }
    }
  }
  for (const item of block.items) {
    if (item.kind === "table") continue;
    xs.push(item.x);
    ys.push(item.y);
  }
  if (!xs.length) return { minX: 0, minY: 0, maxX: 100, maxY: 100 };
  return { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) };
}

export function clientToGeoWorld(
  clientX: number,
  clientY: number,
  rect: DOMRect,
  view: LayoutView,
): { x: number; y: number } {
  const zoom = view.zoom || 1;
  return {
    x: (clientX - rect.left - view.x) / zoom,
    y: -(clientY - rect.top - view.y) / zoom,
  };
}

export function fitGeoView(
  block: ItsPvBlock,
  width: number,
  height: number,
): LayoutView {
  const box = geoBBox(block);
  const pad = 24;
  const spanX = Math.max(box.maxX - box.minX, 8);
  const spanY = Math.max(box.maxY - box.minY, 8);
  const zoom = Math.min(24, Math.max(0.04, Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY)));
  const cx = (box.minX + box.maxX) / 2;
  const cy = (box.minY + box.maxY) / 2;
  return {
    x: width / 2 - zoom * cx,
    y: height / 2 + zoom * cy,
    zoom,
  };
}

export function niceScale(metresPerPx: number, targetPx = 80): { metres: number; px: number } {
  const raw = Math.max(metresPerPx * targetPx, 1e-6);
  const exp = Math.pow(10, Math.floor(Math.log10(raw)));
  const candidates = [1, 2, 5, 10].map((n) => n * exp);
  const metres = candidates.find((n) => n >= raw) ?? exp * 10;
  return { metres, px: metres / metresPerPx };
}

export function crsLabel(crs: PlantCrs | null | undefined, local: { x: number; y: number }): string {
  if (!crs) return `${local.x.toFixed(1)} m, ${local.y.toFixed(1)} m`;
  return `EPSG:${crs.epsg}  E ${ (crs.origin_x + local.x).toFixed(2)}  N ${(crs.origin_y + local.y).toFixed(2)}`;
}

export function geoTrackerForString(block: ItsPvBlock, string: ItsString): GeoTracker | undefined {
  return (block.geo_trackers ?? []).find((t) => t.id === string.table_id);
}

export function equipmentScreenSize(kind: ItsPlacedItem["kind"], zoom: number): { w: number; h: number } {
  const pxW = kind === "its" ? 96 : kind === "sectioning_box" ? 78 : 70;
  const pxH = kind === "its" ? 52 : 40;
  const z = Math.max(zoom, 0.04);
  return { w: pxW / z, h: pxH / z };
}
