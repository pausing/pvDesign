import { geoAxisEnds, hasGeo } from "./geo";
import {
  TABLE_CELL_H_PX,
  TABLE_CELL_W_PX,
  TABLE_INNER_H_PX,
  TABLE_INNER_W_PX,
  TABLE_PAD_PX,
  capacityOf,
  childrenOf,
  combinerForString,
  moduleIsc,
  parentOfMap,
  subtreeCurrent,
  trackerEndsForString,
} from "./itsConnections";
import { firstSpec, itemsOf, specById } from "./itsDesign";
import type { ItsPlacedItem, ItsPvBlock, ItsString } from "../types/project";

export type TrackerUnit = {
  id: string;
  name: string;
  fieldId: string;
  row: number;
  col: number;
  stringIds: string[];
  left: { x: number; y: number };
  right: { x: number; y: number };
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  rotationDeg: number;
  geo: boolean;
};

function stringIndex(string: ItsString): number {
  const raw = Number(string.id.split("-s").pop());
  return Number.isFinite(raw) ? raw : 1;
}

function perTracker(block: ItsPvBlock, table: ItsPlacedItem): number {
  const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
  return tracker?.strings_per_tracker && tracker.strings_per_tracker > 0 ? tracker.strings_per_tracker : 1;
}

function clusterAxis(values: number[], gap: number): number[] {
  const order = values.map((_, i) => i).sort((a, b) => values[a] - values[b]);
  const labels = values.map(() => 0);
  let cluster = 0;
  let prev = values[order[0]] ?? 0;
  for (const i of order) {
    if (values[i] - prev > gap) cluster += 1;
    labels[i] = cluster;
    prev = values[i];
  }
  return labels;
}

export function gridTrackerId(tableId: string, row: number, col: number): string {
  return `${tableId}:r${row}c${col}`;
}

export function listTrackers(block: ItsPvBlock): TrackerUnit[] {
  const units: TrackerUnit[] = [];
  const covered = new Set<string>();

  if (hasGeo(block) && (block.geo_trackers?.length ?? 0) > 0) {
    const trackers = block.geo_trackers ?? [];
    const widths = [...trackers.map((t) => t.width_m)].sort((a, b) => a - b);
    const lengths = [...trackers.map((t) => t.length_m)].sort((a, b) => a - b);
    const rowGap = Math.max(1, (lengths[Math.floor(lengths.length / 2)] ?? 64) * 1.5);
    const colGap = Math.max(2, (widths[Math.floor(widths.length / 2)] ?? 2.4) * 1.5);
    const rows = clusterAxis(trackers.map((t) => t.y), rowGap);
    const cols = clusterAxis(trackers.map((t) => t.x), colGap);
    trackers.forEach((geo, index) => {
      const stringIds = block.strings.filter((s) => s.table_id === geo.id).map((s) => s.id);
      stringIds.forEach((id) => covered.add(id));
      const ends = geoAxisEnds(geo);
      units.push({
        id: geo.id,
        name: geo.type || geo.id,
        fieldId: geo.pv_block_id || block.id,
        row: rows[index],
        col: cols[index],
        stringIds,
        left: ends.left,
        right: ends.right,
        x0: geo.x - geo.width_m / 2,
        y0: geo.y - geo.length_m / 2,
        x1: geo.x + geo.width_m / 2,
        y1: geo.y + geo.length_m / 2,
        rotationDeg: geo.rotation_deg,
        geo: true,
      });
    });
  } else {
    const byTable = new Map<string, ItsString[]>();
    for (const string of block.strings) {
      if (!string.table_id) continue;
      const list = byTable.get(string.table_id) ?? [];
      list.push(string);
      byTable.set(string.table_id, list);
    }
    for (const table of itemsOf(block, "table")) {
      const per = perTracker(block, table);
      const cols = Math.max(1, table.tables_per_row);
      const buckets = new Map<string, ItsString[]>();
      for (const string of byTable.get(table.id) ?? []) {
        const cell = Math.max(0, Math.floor((stringIndex(string) - 1) / per));
        const row = Math.floor(cell / cols);
        const col = cell % cols;
        const key = `${row}:${col}`;
        const list = buckets.get(key) ?? [];
        list.push(string);
        buckets.set(key, list);
      }
      for (let row = 0; row < table.rows; row += 1) {
        for (let col = 0; col < cols; col += 1) {
          const group = (buckets.get(`${row}:${col}`) ?? []).sort((a, b) => stringIndex(a) - stringIndex(b) || a.id.localeCompare(b.id));
          if (!group.length) continue;
          const stringIds = group.map((s) => s.id);
          stringIds.forEach((id) => covered.add(id));
          const ends = trackerEndsForString(block, group[0]);
          const x0 = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX;
          const y0 = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX;
          units.push({
            id: gridTrackerId(table.id, row, col),
            name: `${table.name} · r${row + 1}c${col + 1}`,
            fieldId: table.id,
            row,
            col,
            stringIds,
            left: ends.left,
            right: ends.right,
            x0,
            y0,
            x1: x0 + TABLE_INNER_W_PX,
            y1: y0 + TABLE_INNER_H_PX,
            rotationDeg: 0,
            geo: false,
          });
        }
      }
    }
  }

  for (const string of block.strings) {
    if (covered.has(string.id)) continue;
    const ends = trackerEndsForString(block, string);
    units.push({
      id: `str:${string.id}`,
      name: string.name,
      fieldId: string.table_id ?? "_loose",
      row: 0,
      col: units.length,
      stringIds: [string.id],
      left: ends.left,
      right: ends.right,
      x0: ends.left.x,
      y0: ends.left.y - 4,
      x1: ends.right.x,
      y1: ends.right.y + 4,
      rotationDeg: 0,
      geo: false,
    });
  }

  units.sort((a, b) => a.fieldId.localeCompare(b.fieldId) || a.row - b.row || a.col - b.col || a.id.localeCompare(b.id));
  return units.map((unit) => {
    const pose = block.tracker_poses?.[unit.id];
    if (!pose || unit.geo) return unit;
    const w = unit.x1 - unit.x0;
    const h = unit.y1 - unit.y0;
    const dx = pose.x - (unit.x0 + unit.x1) / 2;
    const dy = pose.y - (unit.y0 + unit.y1) / 2;
    return {
      ...unit,
      name: pose.name || unit.name,
      left: { x: unit.left.x + dx, y: unit.left.y + dy },
      right: { x: unit.right.x + dx, y: unit.right.y + dy },
      x0: pose.x - w / 2,
      y0: pose.y - h / 2,
      x1: pose.x + w / 2,
      y1: pose.y + h / 2,
      rotationDeg: pose.rotation_deg ?? unit.rotationDeg,
    };
  });
}

export function trackerCb(block: ItsPvBlock, unit: TrackerUnit): string | null {
  const parents = new Set(unit.stringIds.map((id) => parentOfMap(block)[id]).filter(Boolean));
  if (parents.size === 1) return [...parents][0];
  return null;
}

export function trackerSplit(block: ItsPvBlock, unit: TrackerUnit): boolean {
  const parents = new Set(unit.stringIds.map((id) => parentOfMap(block)[id]).filter(Boolean));
  return parents.size > 1;
}

export function expandTrackersToStrings(block: ItsPvBlock, ids: string[]): string[] {
  const byId = new Map(listTrackers(block).map((t) => [t.id, t]));
  const out: string[] = [];
  const seen = new Set<string>();
  for (const id of ids) {
    const unit = byId.get(id);
    const parts = unit ? unit.stringIds : [id];
    for (const sid of parts) {
      if (seen.has(sid)) continue;
      seen.add(sid);
      out.push(sid);
    }
  }
  return out;
}

export function trackerCurrent(block: ItsPvBlock, unit: TrackerUnit): number {
  return unit.stringIds.reduce((sum, id) => {
    const string = block.strings.find((s) => s.id === id);
    return sum + (string ? moduleIsc(block, string) : 0);
  }, 0);
}

export function capacityMessage(
  block: ItsPvBlock,
  parent: ItsPlacedItem,
  trackerIds: string[],
): string | null {
  const units = listTrackers(block).filter((t) => trackerIds.includes(t.id));
  const moving = new Set(units.flatMap((t) => t.stringIds));
  const cap = capacityOf(block, parent);
  const existing = childrenOf(block, parent.id).filter((id) => !moving.has(id));
  const usedIn = existing.length + moving.size;
  const usedI =
    existing.reduce((sum, id) => {
      const string = block.strings.find((s) => s.id === id);
      return sum + (string ? moduleIsc(block, string) : subtreeCurrent(block, id));
    }, 0) + units.reduce((sum, t) => sum + trackerCurrent(block, t), 0);
  const parts: string[] = [];
  if (cap.inputs != null && usedIn > cap.inputs) parts.push(`${usedIn}/${cap.inputs} inputs`);
  if (cap.current != null && usedI > cap.current + 1e-6) parts.push(`${usedI.toFixed(1)}/${cap.current} A`);
  if (!parts.length) return null;
  return `${parent.name} would exceed capacity (${parts.join(", ")}).`;
}

export function mixHex(a: string, b: string, t: number): string {
  const parse = (hex: string) => {
    const h = hex.replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  };
  const [ar, ag, ab] = parse(a);
  const [br, bg, bb] = parse(b);
  const r = Math.round(ar + (br - ar) * t);
  const g = Math.round(ag + (bg - ag) * t);
  const bl = Math.round(ab + (bb - ab) * t);
  return `#${[r, g, bl].map((n) => n.toString(16).padStart(2, "0")).join("")}`;
}

export function trackerFillColor(cbId: string | null, split: boolean, unassigned: boolean): string {
  if (split) return "#7c4a12";
  if (unassigned) return "#4a2020";
  if (!cbId) return "#163326";
  return mixHex("#163326", parentColorSafe(cbId), 0.62);
}

function parentColorSafe(id: string): string {
  const palette = ["#60a5fa", "#fbbf24", "#a78bfa", "#34d399", "#f472b6", "#22d3ee", "#fb7185", "#4ade80"];
  let h = 0;
  for (let i = 0; i < id.length; i += 1) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return palette[h % palette.length];
}

export function startEndForTracker(block: ItsPvBlock, unit: TrackerUnit): { x: number; y: number } {
  const first = unit.stringIds[0];
  const string = block.strings.find((s) => s.id === first);
  if (string?.start_x != null && string.start_y != null) return { x: string.start_x, y: string.start_y };
  const box = first ? combinerForString(block, first) : null;
  if (!box) return unit.left;
  return unit.right;
}

export function rectHitsTracker(unit: TrackerUnit, minX: number, minY: number, maxX: number, maxY: number): boolean {
  return unit.x1 >= minX && unit.x0 <= maxX && unit.y1 >= minY && unit.y0 <= maxY;
}

export function descendantTrackerIds(block: ItsPvBlock, parentId: string): string[] {
  const parentOf = parentOfMap(block);
  const kids = new Set<string>();
  const walk = (id: string) => {
    for (const [child, parent] of Object.entries(parentOf)) {
      if (parent === id && !kids.has(child)) {
        kids.add(child);
        walk(child);
      }
    }
  };
  walk(parentId);
  const out: string[] = [];
  for (const unit of listTrackers(block)) {
    if (kids.has(unit.id) || unit.stringIds.some((sid) => kids.has(sid))) out.push(unit.id);
  }
  return out;
}

export function parentIdOfSelection(block: ItsPvBlock, id: string): string | null {
  const parentOf = parentOfMap(block);
  if (parentOf[id]) return parentOf[id];
  const unit = listTrackers(block).find((t) => t.id === id);
  if (!unit) return null;
  const parents = new Set(unit.stringIds.map((sid) => parentOf[sid]).filter(Boolean));
  return parents.size === 1 ? [...parents][0] : null;
}
