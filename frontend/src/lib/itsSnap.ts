import type { ItsPlacementSettings } from "../types/project";

export const DEFAULT_PLACEMENT_SETTINGS: ItsPlacementSettings = {
  magnet: true,
  show_grid: true,
  step_x: 1,
  step_y: 1,
  origin_x: 0,
  origin_y: 0,
  rotation_deg: 0,
  snap_to_asset: false,
  ns_tolerance_deg: 5,
  symbol_cb_m: 2,
  symbol_sb_m: 2.8,
  symbol_its_m: 6,
  stack_gap_m: 0.5,
  row_pitch_m: null,
};

export function placementSettingsOf(
  raw: ItsPlacementSettings | null | undefined,
): ItsPlacementSettings {
  return { ...DEFAULT_PLACEMENT_SETTINGS, ...raw };
}

function step(value: number, fallback = 1): number {
  return !value || Math.abs(value) < 1e-9 ? fallback : value;
}

export function worldToGrid(
  x: number,
  y: number,
  originX: number,
  originY: number,
  rotationDeg: number,
): { x: number; y: number } {
  const rad = (rotationDeg * Math.PI) / 180;
  const dx = x - originX;
  const dy = y - originY;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  return { x: dx * c + dy * s, y: -dx * s + dy * c };
}

export function gridToWorld(
  gx: number,
  gy: number,
  originX: number,
  originY: number,
  rotationDeg: number,
): { x: number; y: number } {
  const rad = (rotationDeg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  return { x: originX + gx * c - gy * s, y: originY + gx * s + gy * c };
}

export function snapToGrid(
  x: number,
  y: number,
  settings: ItsPlacementSettings,
  enabled = true,
): { x: number; y: number } {
  if (!enabled) return { x, y };
  const sx = step(settings.step_x);
  const sy = step(settings.step_y);
  const g = worldToGrid(x, y, settings.origin_x, settings.origin_y, settings.rotation_deg);
  return gridToWorld(
    Math.round(g.x / sx) * sx,
    Math.round(g.y / sy) * sy,
    settings.origin_x,
    settings.origin_y,
    settings.rotation_deg,
  );
}

export type AssetSnapGeom = {
  cx: number;
  cy: number;
  length: number;
  width: number;
  rotationDeg: number;
};

function assetAnchors(g: AssetSnapGeom): { x: number; y: number }[] {
  const hl = Math.max(g.length, 0) / 2;
  const hw = Math.max(g.width, 0) / 2;
  const rad = (g.rotationDeg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  return [
    [0, 0],
    [hl, 0],
    [-hl, 0],
    [0, hw],
    [0, -hw],
  ].map(([lx, ly]) => ({ x: g.cx + lx * c - ly * s, y: g.cy + lx * s + ly * c }));
}

export function snapToAssets(
  x: number,
  y: number,
  others: AssetSnapGeom[],
  threshold: number,
): { x: number; y: number } {
  let best: { x: number; y: number } | null = null;
  let bestD = threshold;
  for (const g of others) {
    for (const a of assetAnchors(g)) {
      const d = Math.hypot(x - a.x, y - a.y);
      if (d <= bestD) {
        bestD = d;
        best = a;
      }
    }
  }
  return best ?? { x, y };
}

export function snapPoint(
  x: number,
  y: number,
  settings: ItsPlacementSettings,
  others: AssetSnapGeom[] = [],
): { x: number; y: number } {
  let next = { x, y };
  if (settings.magnet) next = snapToGrid(x, y, settings, true);
  if (settings.snap_to_asset) {
    const thresh = Math.min(step(settings.step_x), step(settings.step_y), 2);
    next = snapToAssets(next.x, next.y, others, Math.max(thresh, 0.25));
  }
  return next;
}

export function nudgeDelta(
  dxSteps: number,
  dySteps: number,
  settings: ItsPlacementSettings,
  shift = false,
): { x: number; y: number } {
  const mul = shift ? 10 : 1;
  const gx = step(settings.step_x) * dxSteps * mul;
  const gy = step(settings.step_y) * dySteps * mul;
  const a = gridToWorld(0, 0, settings.origin_x, settings.origin_y, settings.rotation_deg);
  const b = gridToWorld(gx, gy, settings.origin_x, settings.origin_y, settings.rotation_deg);
  return { x: b.x - a.x, y: b.y - a.y };
}
