import type { GeoTracker, ItsItemKind, ItsPvBlock } from "../types/project";
import { hasGeo } from "./geo";
import { uid } from "./ids";
import { recomputeStringStarts } from "./itsConnections";
import { firstSpec, itemsOf, newItsItem, syncStringsFromTables } from "./itsDesign";
import { listTrackers } from "./itsTrackers";

export function translateAssetsCanvas(block: ItsPvBlock, ids: string[], dx: number, dy: number): ItsPvBlock {
  if (!dx && !dy) return block;
  const selected = new Set(ids);
  let working = block;

  if (hasGeo(working)) {
    working = {
      ...working,
      geo_trackers: (working.geo_trackers ?? []).map((g) =>
        selected.has(g.id) ? { ...g, x: g.x + dx, y: g.y + dy } : g,
      ),
    };
  }

  const poses = { ...(working.tracker_poses ?? {}) };
  for (const unit of listTrackers(working)) {
    if (unit.geo || !selected.has(unit.id)) continue;
    const cx = (unit.x0 + unit.x1) / 2 + dx;
    const cy = (unit.y0 + unit.y1) / 2 + dy;
    poses[unit.id] = {
      x: cx,
      y: cy,
      rotation_deg: poses[unit.id]?.rotation_deg ?? unit.rotationDeg,
      name: poses[unit.id]?.name ?? unit.name,
    };
  }

  working = {
    ...working,
    tracker_poses: poses,
    items: working.items.map((item) =>
      selected.has(item.id) && item.kind !== "table" ? { ...item, x: item.x + dx, y: item.y + dy } : item,
    ),
  };

  return recomputeStringStarts(working);
}

export function rotateAssets(block: ItsPvBlock, ids: string[], rotationDeg: number): ItsPvBlock {
  const selected = new Set(ids);
  let working = block;
  if (hasGeo(working)) {
    working = {
      ...working,
      geo_trackers: (working.geo_trackers ?? []).map((g) =>
        selected.has(g.id) ? { ...g, rotation_deg: rotationDeg } : g,
      ),
    };
  }
  const poses = { ...(working.tracker_poses ?? {}) };
  for (const unit of listTrackers(working)) {
    if (unit.geo || !selected.has(unit.id)) continue;
    const cx = (unit.x0 + unit.x1) / 2;
    const cy = (unit.y0 + unit.y1) / 2;
    poses[unit.id] = {
      x: poses[unit.id]?.x ?? cx,
      y: poses[unit.id]?.y ?? cy,
      rotation_deg: rotationDeg,
      name: poses[unit.id]?.name ?? unit.name,
    };
  }
  working = {
    ...working,
    tracker_poses: poses,
    items: working.items.map((item) => (selected.has(item.id) ? { ...item, rotation_deg: rotationDeg } : item)),
  };
  return recomputeStringStarts(working);
}

export function placeNewAsset(
  block: ItsPvBlock,
  kind: "tracker" | "string_box" | "sectioning_box" | "its",
  x: number,
  y: number,
): ItsPvBlock {
  if (kind === "tracker") {
    if (hasGeo(block)) {
      const spec = firstSpec(block, "tracker");
      const tracker: GeoTracker = {
        id: uid("trk"),
        type: spec?.name ?? "Tracker",
        x,
        y,
        rotation_deg: 0,
        length_m: spec?.table_length_m ?? 64,
        width_m: spec?.table_width_m ?? 2.4,
        strings: spec?.strings_per_tracker && spec.strings_per_tracker > 0 ? spec.strings_per_tracker : 2,
        pv_block_id: block.id,
      };
      return syncStringsFromTables({ ...block, geo_trackers: [...(block.geo_trackers ?? []), tracker] });
    }
    const spec = firstSpec(block, "tracker");
    const table = newItsItem("table", spec?.id ?? null, `Tracker ${itemsOf(block, "table").length + 1}`);
    return syncStringsFromTables({
      ...block,
      items: [...block.items, { ...table, x, y, rows: 1, tables_per_row: 1 }],
    });
  }
  const itemKind = kind as ItsItemKind;
  const spec = firstSpec(block, kind);
  const counts = {
    string_box: itemsOf(block, "string_box").length,
    sectioning_box: itemsOf(block, "sectioning_box").length,
    its: itemsOf(block, "its").length,
  };
  const labels = { string_box: "CB", sectioning_box: "SB", its: "ITS" };
  const item = newItsItem(itemKind, spec?.id ?? null, `${labels[kind]} ${counts[kind] + 1}`);
  return { ...block, items: [...block.items, { ...item, x, y, rows: 1, tables_per_row: 1 }] };
}

export function deleteAssets(block: ItsPvBlock, ids: string[]): ItsPvBlock {
  const selected = new Set(ids);
  const units = listTrackers(block);
  const tableDeletes = new Set<string>();
  for (const unit of units) {
    if (!selected.has(unit.id) || unit.geo) continue;
    const field = itemsOf(block, "table").find((t) => t.id === unit.fieldId);
    if (field && field.rows * field.tables_per_row <= 1) tableDeletes.add(field.id);
  }
  const geos = (block.geo_trackers ?? []).filter((g) => !selected.has(g.id));
  const items = block.items.filter((i) => !selected.has(i.id) && !tableDeletes.has(i.id));
  const poses = Object.fromEntries(
    Object.entries(block.tracker_poses ?? {}).filter(([k]) => !selected.has(k)),
  );
  const drop = new Set([...selected, ...tableDeletes]);
  const parent_of = Object.fromEntries(
    Object.entries(block.assignments.parent_of ?? {}).filter(([c, p]) => !drop.has(c) && !drop.has(p)),
  );
  let working: ItsPvBlock = {
    ...block,
    geo_trackers: geos,
    items,
    tracker_poses: poses,
    assignments: { ...block.assignments, parent_of },
  };
  working = syncStringsFromTables(working);
  return recomputeStringStarts(working);
}

export function applyArrangePoses(
  block: ItsPvBlock,
  poses: { id: string; x: number; y: number; rotation: number }[],
): ItsPvBlock {
  let working = block;
  for (const p of poses) {
    working = setAbsolutePosition(working, p.id, p.x, p.y);
    working = rotateAssets(working, [p.id], p.rotation);
  }
  return { ...working, rotation_north_cw: true };
}

export function setAbsolutePosition(block: ItsPvBlock, id: string, x: number, y: number): ItsPvBlock {
  const unit = listTrackers(block).find((t) => t.id === id);
  const item = block.items.find((i) => i.id === id);
  if (hasGeo(block) && (block.geo_trackers ?? []).some((g) => g.id === id)) {
    return recomputeStringStarts({
      ...block,
      geo_trackers: (block.geo_trackers ?? []).map((g) => (g.id === id ? { ...g, x, y } : g)),
    });
  }
  if (unit && !unit.geo) {
    const poses = { ...(block.tracker_poses ?? {}) };
    poses[id] = { x, y, rotation_deg: poses[id]?.rotation_deg ?? unit.rotationDeg, name: poses[id]?.name ?? unit.name };
    return recomputeStringStarts({ ...block, tracker_poses: poses });
  }
  if (item) {
    return recomputeStringStarts({
      ...block,
      items: block.items.map((i) => (i.id === id ? { ...i, x, y } : i)),
    });
  }
  return block;
}
