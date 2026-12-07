import type { TrackerUnit } from "./itsTrackers";

export function pointInRotatedRect(
  px: number,
  py: number,
  cx: number,
  cy: number,
  length: number,
  width: number,
  rotationDeg: number,
): boolean {
  const rad = (rotationDeg * Math.PI) / 180;
  const dx = px - cx;
  const dy = py - cy;
  const c = Math.cos(-rad);
  const s = Math.sin(-rad);
  const lx = dx * c - dy * s;
  const ly = dx * s + dy * c;
  return Math.abs(lx) <= length / 2 && Math.abs(ly) <= width / 2;
}

export function trackerHit(unit: TrackerUnit, x: number, y: number): boolean {
  const cx = (unit.x0 + unit.x1) / 2;
  const cy = (unit.y0 + unit.y1) / 2;
  return pointInRotatedRect(x, y, cx, cy, unit.x1 - unit.x0, unit.y1 - unit.y0, unit.rotationDeg);
}

export function pointInPolygon(x: number, y: number, ring: { x: number; y: number }[]): boolean {
  if (ring.length < 3) return false;
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const xi = ring[i].x;
    const yi = ring[i].y;
    const xj = ring[j].x;
    const yj = ring[j].y;
    const intersect = yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

export function rectsOverlap(
  ax0: number,
  ay0: number,
  ax1: number,
  ay1: number,
  bx0: number,
  by0: number,
  bx1: number,
  by1: number,
): boolean {
  return ax1 >= bx0 && ax0 <= bx1 && ay1 >= by0 && ay0 <= by1;
}

export function viewWorldBox(
  view: { x: number; y: number; zoom: number },
  width: number,
  height: number,
  geo: boolean,
  pad = 40,
): { minX: number; minY: number; maxX: number; maxY: number } {
  const z = view.zoom || 1;
  const minX = (0 - view.x) / z;
  const maxX = (width - view.x) / z;
  if (geo) {
    const maxY = -(0 - view.y) / z;
    const minY = -(height - view.y) / z;
    const p = pad / z;
    return { minX: minX - p, minY: minY - p, maxX: maxX + p, maxY: maxY + p };
  }
  const minY = (0 - view.y) / z;
  const maxY = (height - view.y) / z;
  const p = pad / z;
  return { minX: minX - p, minY: minY - p, maxX: maxX + p, maxY: maxY + p };
}
