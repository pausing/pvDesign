import type { ItsPlacementSettings } from "../types/project";
import { snapPoint } from "./itsSnap";

export type Anchor = "first" | "north" | "west";
export type SortOrder = "current" | "id" | "x" | "y";
export type NsDir = "south" | "north";
export type EwDir = "east" | "west";
export type Align = "left" | "right" | "center_x" | "top" | "bottom" | "center_y";

export type ArrangeGeom = {
  id: string;
  cx: number;
  cy: number;
  length: number;
  width: number;
  rotation: number;
};

export type ArrangePose = { id: string; x: number; y: number; rotation: number };

function sortItems(items: ArrangeGeom[], order: SortOrder, currentIds: string[]): ArrangeGeom[] {
  const byId = new Map(items.map((g) => [g.id, g]));
  if (order === "current") return currentIds.map((i) => byId.get(i)).filter((g): g is ArrangeGeom => Boolean(g));
  if (order === "id") return [...items].sort((a, b) => a.id.localeCompare(b.id));
  if (order === "x") return [...items].sort((a, b) => a.cx - b.cx || a.cy - b.cy || a.id.localeCompare(b.id));
  return [...items].sort((a, b) => a.cy - b.cy || a.cx - b.cx || a.id.localeCompare(b.id));
}

function pickAnchor(items: ArrangeGeom[], mode: Anchor, currentIds: string[], yUp = false): ArrangeGeom {
  if (mode === "north") {
    return [...items].sort((a, b) => (yUp ? b.cy - a.cy : a.cy - b.cy) || a.cx - b.cx || a.id.localeCompare(b.id))[0];
  }
  if (mode === "west") return [...items].sort((a, b) => a.cx - b.cx || a.cy - b.cy || a.id.localeCompare(b.id))[0];
  const byId = new Map(items.map((g) => [g.id, g]));
  for (const id of currentIds) {
    const g = byId.get(id);
    if (g) return g;
  }
  return items[0];
}

function southSign(yUp: boolean): number {
  return yUp ? -1 : 1;
}

function snapMany(poses: ArrangePose[], settings: ItsPlacementSettings | null | undefined): ArrangePose[] {
  if (!settings || (!settings.magnet && !settings.snap_to_asset)) return poses;
  const rest: { cx: number; cy: number; length: number; width: number; rotationDeg: number }[] = [];
  return poses.map((p) => {
    const n = snapPoint(p.x, p.y, settings, rest);
    rest.push({ cx: n.x, cy: n.y, length: 0.1, width: 0.1, rotationDeg: 0 });
    return { ...p, x: n.x, y: n.y };
  });
}

export function stackNs(
  items: ArrangeGeom[],
  currentIds: string[],
  opts: {
    gap?: number;
    direction?: NsDir;
    anchor?: Anchor;
    sort?: SortOrder;
    settings?: ItsPlacementSettings | null;
    yUp?: boolean;
  } = {},
): ArrangePose[] {
  const ordered = sortItems(items, opts.sort ?? "current", currentIds);
  if (!ordered.length) return [];
  const anc = pickAnchor(ordered, opts.anchor ?? "first", currentIds, opts.yUp ?? false);
  const rest = ordered.filter((g) => g.id !== anc.id);
  const ySign = (opts.direction ?? "south") === "south" ? southSign(opts.yUp ?? false) : -southSign(opts.yUp ?? false);
  const poses: ArrangePose[] = [{ id: anc.id, x: anc.cx, y: anc.cy, rotation: 0 }];
  let cursor = anc.cy;
  let prevHalf = anc.length / 2;
  const gap = Math.max(opts.gap ?? 0.5, 0);
  for (const g of rest) {
    cursor += ySign * (prevHalf + g.length / 2 + gap);
    poses.push({ id: g.id, x: anc.cx, y: cursor, rotation: 0 });
    prevHalf = g.length / 2;
  }
  return snapMany(poses, opts.settings);
}

export function rowEw(
  items: ArrangeGeom[],
  currentIds: string[],
  opts: {
    pitch: number;
    direction?: EwDir;
    anchor?: Anchor;
    sort?: SortOrder;
    settings?: ItsPlacementSettings | null;
  },
): ArrangePose[] {
  const ordered = sortItems(items, opts.sort ?? "current", currentIds);
  if (!ordered.length) return [];
  const anc = pickAnchor(ordered, opts.anchor ?? "first", currentIds);
  const rest = ordered.filter((g) => g.id !== anc.id);
  const xSign = (opts.direction ?? "east") === "west" ? -1 : 1;
  const step = Math.max(opts.pitch, 0.01);
  const poses: ArrangePose[] = [{ id: anc.id, x: anc.cx, y: anc.cy, rotation: 0 }];
  rest.forEach((g, i) => {
    poses.push({ id: g.id, x: anc.cx + xSign * step * (i + 1), y: anc.cy, rotation: 0 });
  });
  return snapMany(poses, opts.settings);
}

export function gridNm(
  items: ArrangeGeom[],
  currentIds: string[],
  opts: {
    columns: number;
    pitchX: number;
    gapY: number;
    anchor?: Anchor;
    sort?: SortOrder;
    settings?: ItsPlacementSettings | null;
    yUp?: boolean;
  },
): ArrangePose[] {
  const ordered = sortItems(items, opts.sort ?? "current", currentIds);
  if (!ordered.length) return [];
  const cols = Math.max(1, Math.floor(opts.columns));
  const anc = pickAnchor(ordered, opts.anchor ?? "first", currentIds, opts.yUp ?? false);
  const seq = [anc, ...ordered.filter((g) => g.id !== anc.id)];
  const south = southSign(opts.yUp ?? false);
  const poses: ArrangePose[] = seq.map((g, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    return {
      id: g.id,
      x: anc.cx + col * Math.max(opts.pitchX, 0.01),
      y: anc.cy + row * south * (seq[0].length + Math.max(opts.gapY, 0)),
      rotation: 0,
    };
  });
  return snapMany(poses, opts.settings);
}

export function alignPoses(
  items: ArrangeGeom[],
  mode: Align,
  opts: { settings?: ItsPlacementSettings | null; yUp?: boolean } = {},
): ArrangePose[] {
  if (!items.length) return [];
  const xs = items.map((g) => g.cx);
  const ys = items.map((g) => g.cy);
  const yUp = opts.yUp ?? false;
  const north = yUp ? Math.max(...ys) : Math.min(...ys);
  const south = yUp ? Math.min(...ys) : Math.max(...ys);
  const targetX: Record<string, number> = { left: Math.min(...xs), right: Math.max(...xs), center_x: xs.reduce((a, b) => a + b, 0) / xs.length };
  const targetY: Record<string, number> = { top: north, bottom: south, center_y: ys.reduce((a, b) => a + b, 0) / ys.length };
  const poses = items.map((g) => ({
    id: g.id,
    x: targetX[mode] ?? g.cx,
    y: targetY[mode] ?? g.cy,
    rotation: g.rotation,
  }));
  return snapMany(poses, opts.settings);
}

export function distributePoses(
  items: ArrangeGeom[],
  axis: "x" | "y",
  opts: { settings?: ItsPlacementSettings | null } = {},
): ArrangePose[] {
  const ordered = [...items].sort((a, b) => (axis === "x" ? a.cx - b.cx : a.cy - b.cy) || a.id.localeCompare(b.id));
  if (ordered.length < 3) return ordered.map((g) => ({ id: g.id, x: g.cx, y: g.cy, rotation: g.rotation }));
  const lo = ordered[0];
  const hi = ordered[ordered.length - 1];
  const n = ordered.length - 1;
  const poses = ordered.map((g, i) => {
    const t = i / n;
    return axis === "x"
      ? { id: g.id, x: lo.cx + (hi.cx - lo.cx) * t, y: g.cy, rotation: g.rotation }
      : { id: g.id, x: g.cx, y: lo.cy + (hi.cy - lo.cy) * t, rotation: g.rotation };
  });
  return snapMany(poses, opts.settings);
}

export function matchRotation(items: ArrangeGeom[], currentIds: string[]): ArrangePose[] {
  if (!items.length) return [];
  const byId = new Map(items.map((g) => [g.id, g]));
  const src = currentIds.map((id) => byId.get(id)).find(Boolean) ?? items[0];
  return items.map((g) => ({ id: g.id, x: g.cx, y: g.cy, rotation: src.rotation }));
}

export function mirrorPoses(
  items: ArrangeGeom[],
  axis: "x" | "y",
  currentIds: string[],
  opts: { settings?: ItsPlacementSettings | null } = {},
): ArrangePose[] {
  if (!items.length) return [];
  const byId = new Map(items.map((g) => [g.id, g]));
  const anc = currentIds.map((id) => byId.get(id)).find(Boolean) ?? items[0];
  const poses = items.map((g) =>
    axis === "x"
      ? { id: g.id, x: 2 * anc.cx - g.cx, y: g.cy, rotation: (-g.rotation) % 360 }
      : { id: g.id, x: g.cx, y: 2 * anc.cy - g.cy, rotation: (180 - g.rotation) % 360 },
  );
  return snapMany(poses, opts.settings);
}
