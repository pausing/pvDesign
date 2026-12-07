import { geoAxisEnds, geoTrackerForString, hasGeo } from "./geo";
import { axisUnit, DEFAULT_NS_TOLERANCE_DEG, nsDeviationDeg } from "./itsOrient";
import type {
  ItsAssetKind,
  ItsAssetSpec,
  ItsAssignments,
  ItsElectricalLevel,
  ItsItemKind,
  ItsPlacedItem,
  ItsPvBlock,
  ItsString,
  ItsValidation,
  ItsWarning,
} from "../types/project";

function itemsOf(block: ItsPvBlock, kind: ItsItemKind) {
  return block.items.filter((item) => item.kind === kind);
}
function firstSpec(block: ItsPvBlock, kind: ItsAssetKind) {
  return block.catalog.find((spec) => spec.kind === kind);
}
function specById(block: ItsPvBlock, id: string | null | undefined) {
  if (!id) return undefined;
  return block.catalog.find((spec) => spec.id === id);
}

export const CABLE_METRIC = "manhattan";
export const TABLE_CELL_W_PX = 18;
export const TABLE_CELL_H_PX = 28;
export const TABLE_INNER_W_PX = 12;
export const TABLE_INNER_H_PX = 22;
export const TABLE_PAD_PX = 3;

export const LEVEL_KEY_STRING = "string";
export const LEVEL_KEY_CB = "combiner_box";
export const LEVEL_KEY_SB = "sectioning_box";
export const LEVEL_KEY_SKID = "skid";

const DEFAULT_SPECS: { id: string; key: string; label: string; item_kind: string }[] = [
  { id: "lvl-string", key: LEVEL_KEY_STRING, label: "String", item_kind: "string" },
  { id: "lvl-cb", key: LEVEL_KEY_CB, label: "Combiner box (CB)", item_kind: "string_box" },
  { id: "lvl-sb", key: LEVEL_KEY_SB, label: "Sectioning box (SB)", item_kind: "sectioning_box" },
  { id: "lvl-skid", key: LEVEL_KEY_SKID, label: "Inverter/transformer skid", item_kind: "its" },
];

export function parentOfMap(block: ItsPvBlock): Record<string, string> {
  const parent = { ...(block.assignments.parent_of ?? {}) };
  if (Object.keys(parent).length) return parent;
  return { ...block.assignments.string_to_box, ...block.assignments.box_to_its };
}

export function defaultElectricalLevels(includeSb = true, sbCount = 0): ItsElectricalLevel[] {
  return DEFAULT_SPECS.map((spec, order) => ({
    id: spec.id,
    key: spec.key,
    label: spec.label,
    order,
    enabled: spec.key === LEVEL_KEY_SB ? includeSb : true,
    item_kind: spec.item_kind,
    count: spec.key === LEVEL_KEY_SB ? sbCount : 0,
  }));
}

export function ensureElectricalLevels(block: ItsPvBlock): ItsElectricalLevel[] {
  const existing = block.hierarchy?.electrical_levels ?? [];
  const hasSb = block.items.some((item) => item.kind === "sectioning_box");
  if (!existing.length) {
    const levels = defaultElectricalLevels(hasSb, itemsOf(block, "sectioning_box").length);
    return levels.map((level) => {
      if (level.key === LEVEL_KEY_STRING) return { ...level, count: block.strings.length };
      if (level.key === LEVEL_KEY_CB) return { ...level, count: itemsOf(block, "string_box").length };
      if (level.key === LEVEL_KEY_SKID) return { ...level, count: itemsOf(block, "its").length };
      return level;
    });
  }
  const byId = new Map(existing.map((l) => [l.id, l]));
  const byKey = new Map(existing.map((l) => [l.key, l]));
  const used = new Set<string>();
  const next: ItsElectricalLevel[] = [];
  DEFAULT_SPECS.forEach((spec, order) => {
    const found = byId.get(spec.id) ?? byKey.get(spec.key);
    if (found) {
      next.push(found);
      used.add(found.id);
      return;
    }
    next.push({
      id: spec.id,
      key: spec.key,
      label: spec.label,
      order,
      enabled: spec.key === LEVEL_KEY_SB ? hasSb : true,
      item_kind: spec.item_kind,
      count: 0,
    });
  });
  existing.filter((l) => !used.has(l.id)).forEach((l) => next.push(l));
  return [...next].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
}

export function isStringLevel(level: ItsElectricalLevel): boolean {
  return level.key === LEVEL_KEY_STRING || level.item_kind === "string";
}

export function itemKindForLevel(level: ItsElectricalLevel): string {
  if (level.item_kind) return level.item_kind;
  if (level.key === LEVEL_KEY_CB) return "string_box";
  if (level.key === LEVEL_KEY_SB) return "sectioning_box";
  if (level.key === LEVEL_KEY_SKID) return "its";
  if (level.key === LEVEL_KEY_STRING) return "string";
  return "node";
}

export function instancesForLevel(block: ItsPvBlock, level: ItsElectricalLevel): (ItsPlacedItem | ItsString)[] {
  if (isStringLevel(level)) return block.strings;
  const kind = itemKindForLevel(level);
  const items = block.items.filter((item) => item.kind === kind);
  if (kind === "node") return items.filter((item) => item.level_id === level.id);
  const tagged = items.filter((item) => item.level_id === level.id);
  if (tagged.length) return tagged;
  return items.filter((item) => !item.level_id);
}

export function enabledLevels(block: ItsPvBlock): ItsElectricalLevel[] {
  return ensureElectricalLevels(block).filter((l) => l.enabled);
}

export function connectionLevels(block: ItsPvBlock): ItsElectricalLevel[] {
  return enabledLevels(block).filter((level) => isStringLevel(level) || instancesForLevel(block, level).length);
}

export function nextLevelUp(block: ItsPvBlock, levelId: string): ItsElectricalLevel | null {
  const stack = connectionLevels(block);
  const index = stack.findIndex((l) => l.id === levelId);
  if (index < 0 || index + 1 >= stack.length) return null;
  return stack[index + 1];
}

export function parentColor(id: string): string {
  const palette = ["#60a5fa", "#fbbf24", "#a78bfa", "#34d399", "#f472b6", "#22d3ee", "#fb7185", "#4ade80"];
  let h = 0;
  for (let i = 0; i < id.length; i += 1) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return palette[h % palette.length];
}

export function assetAnchor(item: ItsPlacedItem, block?: ItsPvBlock): { x: number; y: number } {
  if (block && hasGeo(block) && item.kind !== "table") return { x: item.x, y: item.y };
  if (item.kind === "its") return { x: item.x + 44, y: item.y + 26 };
  if (item.kind === "sectioning_box") return { x: item.x + 32, y: item.y + 20 };
  if (item.kind === "string_box") return { x: item.x + 28, y: item.y + 18 };
  return { x: item.x + 24, y: item.y + 18 };
}

export function trackerEndsForString(block: ItsPvBlock, string: ItsString): { left: { x: number; y: number }; right: { x: number; y: number } } {
  const geo = geoTrackerForString(block, string);
  if (geo) return geoAxisEnds(geo);
  const table = itemsOf(block, "table").find((item) => item.id === string.table_id);
  if (!table) return { left: { x: 80, y: 80 }, right: { x: 102, y: 80 } };
  const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
  const per = tracker?.strings_per_tracker && tracker.strings_per_tracker > 0 ? tracker.strings_per_tracker : 1;
  const raw = Number(string.id.split("-s").pop());
  const index = Number.isFinite(raw) ? raw : 1;
  const cell = Math.max(0, Math.floor((index - 1) / per));
  const cols = Math.max(1, table.tables_per_row);
  const row = Math.floor(cell / cols);
  const col = cell % cols;
  let cx = table.x + TABLE_PAD_PX + col * TABLE_CELL_W_PX + TABLE_INNER_W_PX / 2;
  let cy = table.y + TABLE_PAD_PX + row * TABLE_CELL_H_PX + TABLE_INNER_H_PX / 2;
  const pose = block.tracker_poses?.[`${table.id}:r${row}c${col}`];
  const rot = pose?.rotation_deg ?? 0;
  if (pose) {
    cx = pose.x;
    cy = pose.y;
  }
  const half = TABLE_INNER_H_PX / 2;
  const [dx, dy] = axisUnit(rot, false);
  return { left: { x: cx - dx * half, y: cy - dy * half }, right: { x: cx + dx * half, y: cy + dy * half } };
}

function tableScale(tracker?: ItsAssetSpec, block?: ItsPvBlock): { sx: number; sy: number } {
  if (block && hasGeo(block)) return { sx: 1, sy: 1 };
  const length = tracker?.table_length_m && tracker.table_length_m > 0 ? tracker.table_length_m : 64;
  const width = tracker?.table_width_m && tracker.table_width_m > 0 ? tracker.table_width_m : 2.4;
  return { sx: width / TABLE_INNER_W_PX, sy: length / TABLE_INNER_H_PX };
}

function manhattanM(dx: number, dy: number, sx: number, sy: number): number {
  return Math.abs(dx) * sx + Math.abs(dy) * sy;
}

export function combinerForString(block: ItsPvBlock, stringId: string): ItsPlacedItem | null {
  const parentOf = parentOfMap(block);
  const boxes = new Map(itemsOf(block, "string_box").map((b) => [b.id, b]));
  let cursor: string | undefined = parentOf[stringId];
  const seen = new Set<string>();
  while (cursor && !seen.has(cursor)) {
    seen.add(cursor);
    const box = boxes.get(cursor);
    if (box) return box;
    cursor = parentOf[cursor];
  }
  const parent = parentOf[stringId];
  return parent ? (block.items.find((item) => item.id === parent) ?? null) : null;
}

export function recomputeStringStarts(block: ItsPvBlock): ItsPvBlock {
  const strings = block.strings.map((string) => {
    const { left, right } = trackerEndsForString(block, string);
    const box = combinerForString(block, string.id);
    const table = itemsOf(block, "table").find((item) => item.id === string.table_id);
    const tracker = specById(block, table?.spec_id) ?? firstSpec(block, "tracker");
    const { sx, sy } = tableScale(tracker, block);
    if (!box) return { ...string, start_x: left.x, start_y: left.y, cable_length_m: null, cable_length_euclid_m: null };
    const anchor = assetAnchor(box, block);
    const dLeft = manhattanM(left.x - anchor.x, left.y - anchor.y, sx, sy);
    const dRight = manhattanM(right.x - anchor.x, right.y - anchor.y, sx, sy);
    const start = dRight < dLeft ? right : left;
    const length = dRight < dLeft ? dRight : dLeft;
    const euclid = Math.hypot((start.x - anchor.x) * sx, (start.y - anchor.y) * sy);
    return {
      ...string,
      start_x: start.x,
      start_y: start.y,
      cable_length_m: Math.round(length * 1000) / 1000,
      cable_length_euclid_m: Math.round(euclid * 1000) / 1000,
    };
  });
  return { ...block, strings };
}

export function mirrorLegacyAssignments(block: ItsPvBlock): ItsPvBlock {
  const parentOf = parentOfMap(block);
  const stringIds = new Set(block.strings.map((s) => s.id));
  const boxIds = new Set(itemsOf(block, "string_box").map((b) => b.id));
  const itsIds = new Set(itemsOf(block, "its").map((b) => b.id));
  const sbIds = new Set(itemsOf(block, "sectioning_box").map((b) => b.id));
  const string_to_box: Record<string, string> = {};
  for (const sid of stringIds) {
    let cursor: string | undefined = parentOf[sid];
    const seen = new Set<string>();
    while (cursor && !seen.has(cursor)) {
      seen.add(cursor);
      if (boxIds.has(cursor)) {
        string_to_box[sid] = cursor;
        break;
      }
      cursor = parentOf[cursor];
    }
  }
  const box_to_its: Record<string, string> = {};
  for (const bid of boxIds) {
    let cursor: string | undefined = parentOf[bid];
    const seen = new Set<string>();
    while (cursor && !seen.has(cursor)) {
      seen.add(cursor);
      if (itsIds.has(cursor)) {
        box_to_its[bid] = cursor;
        break;
      }
      cursor = sbIds.has(cursor) ? parentOf[cursor] : parentOf[cursor];
    }
  }
  const assignments: ItsAssignments = { parent_of: parentOf, string_to_box, box_to_its };
  return { ...block, assignments };
}

export function setParentOf(block: ItsPvBlock, parentOf: Record<string, string>): ItsPvBlock {
  const valid = new Set([...block.items.map((i) => i.id), ...block.strings.map((s) => s.id)]);
  const cleaned: Record<string, string> = {};
  for (const [child, parent] of Object.entries(parentOf)) {
    if (valid.has(child) && valid.has(parent) && child !== parent) cleaned[child] = parent;
  }
  return recomputeStringStarts(mirrorLegacyAssignments({ ...block, assignments: { parent_of: cleaned, string_to_box: {}, box_to_its: {} } }));
}

export function assignChildrenToParent(block: ItsPvBlock, childIds: string[], parentId: string | null): ItsPvBlock {
  const parentOf = { ...parentOfMap(block) };
  for (const id of childIds) {
    if (parentId) parentOf[id] = parentId;
    else delete parentOf[id];
  }
  return setParentOf(block, parentOf);
}

export function moduleIsc(block: ItsPvBlock, string: ItsString): number {
  const stringSpec = specById(block, string.spec_id) ?? firstSpec(block, "string");
  const module = specById(block, stringSpec?.module_spec_id) ?? firstSpec(block, "module");
  return module?.isc_a && module.isc_a > 0 ? module.isc_a : 0;
}

export function capacityOf(block: ItsPvBlock, item: ItsPlacedItem): { inputs: number | null; current: number | null } {
  const spec = specById(block, item.spec_id);
  return {
    inputs: item.max_inputs ?? spec?.inputs ?? null,
    current: item.max_current_a ?? spec?.max_current_a ?? null,
  };
}

export function childrenOf(block: ItsPvBlock, parentId: string): string[] {
  return Object.entries(parentOfMap(block))
    .filter(([, parent]) => parent === parentId)
    .map(([child]) => child);
}

export function subtreeCurrent(block: ItsPvBlock, assetId: string, visiting = new Set<string>()): number {
  if (visiting.has(assetId)) return 0;
  visiting.add(assetId);
  const string = block.strings.find((s) => s.id === assetId);
  if (string) return moduleIsc(block, string);
  return childrenOf(block, assetId).reduce((sum, child) => sum + subtreeCurrent(block, child, visiting), 0);
}

export function manhattanPolyline(x1: number, y1: number, x2: number, y2: number): { x: number; y: number }[] {
  return [
    { x: x1, y: y1 },
    { x: x2, y: y1 },
    { x: x2, y: y2 },
  ];
}

export function connectionOverlays(block: ItsPvBlock): { fromId: string; toId: string; points: { x: number; y: number }[]; parentId: string }[] {
  const parentOf = parentOfMap(block);
  const byItem = new Map(block.items.map((i) => [i.id, i]));
  const stringIds = new Set(block.strings.map((s) => s.id));
  const lines: { fromId: string; toId: string; points: { x: number; y: number }[]; parentId: string }[] = [];
  const trackerKeys = new Set<string>();
  for (const string of block.strings) {
    const parent = parentOf[string.id];
    if (!parent) continue;
    const pItem = byItem.get(parent);
    if (!pItem) continue;
    const { left } = trackerEndsForString(block, string);
    const key = `${string.table_id ?? string.id}:${left.x}:${left.y}:${parent}`;
    if (trackerKeys.has(key)) continue;
    trackerKeys.add(key);
    const a2 = assetAnchor(pItem, block);
    const x1 = string.start_x ?? left.x;
    const y1 = string.start_y ?? left.y;
    lines.push({ fromId: string.table_id ?? string.id, toId: parent, points: manhattanPolyline(x1, y1, a2.x, a2.y), parentId: parent });
  }
  for (const [child, parent] of Object.entries(parentOf)) {
    if (stringIds.has(child)) continue;
    const pItem = byItem.get(parent);
    const cItem = byItem.get(child);
    if (!pItem || !cItem) continue;
    const a1 = assetAnchor(cItem, block);
    const a2 = assetAnchor(pItem, block);
    lines.push({ fromId: child, toId: parent, points: manhattanPolyline(a1.x, a1.y, a2.x, a2.y), parentId: parent });
  }
  return lines;
}

export function patchItemCapacity(
  block: ItsPvBlock,
  id: string,
  patch: { max_inputs?: number | null; max_current_a?: number | null },
): ItsPvBlock {
  return {
    ...block,
    items: block.items.map((item) => (item.id === id ? { ...item, ...patch } : item)),
  };
}

export function connectionTableRows(block: ItsPvBlock) {
  const higher = connectionLevels(block).filter((l) => !isStringLevel(l));
  const parentOf = parentOfMap(block);
  const byId = new Map(block.items.map((i) => [i.id, i]));
  return block.strings.map((string) => {
    const chain: string[] = [];
    let cursor: string | undefined = parentOf[string.id];
    const seen = new Set<string>();
    while (cursor && !seen.has(cursor)) {
      seen.add(cursor);
      chain.push(cursor);
      cursor = parentOf[cursor];
    }
    const parents: Record<string, string | null> = {};
    const parentNames: Record<string, string | null> = {};
    for (const level of higher) {
      const ids = new Set(instancesForLevel(block, level).map((i) => i.id));
      const found = chain.find((id) => ids.has(id)) ?? null;
      parents[level.id] = found;
      parentNames[level.id] = found ? (byId.get(found)?.name ?? found) : null;
    }
    return { string, parents, parentNames };
  });
}

export function levelOfInstance(block: ItsPvBlock, id: string): ItsElectricalLevel | null {
  for (const level of ensureElectricalLevels(block)) {
    if (instancesForLevel(block, level).some((item) => item.id === id)) return level;
  }
  return null;
}

export function validateConnections(block: ItsPvBlock): ItsValidation {
  const parentOf = parentOfMap(block);
  const warnings: ItsWarning[] = [];
  const valid = new Set([...block.items.map((i) => i.id), ...block.strings.map((s) => s.id)]);
  let cycles = 0;
  const seen = new Set<string>();
  for (const start of Object.keys(parentOf)) {
    if (seen.has(start)) continue;
    const local = new Set<string>();
    let cursor: string | undefined = start;
    while (cursor) {
      if (local.has(cursor)) {
        cycles += 1;
        break;
      }
      if (seen.has(cursor)) break;
      local.add(cursor);
      cursor = parentOf[cursor];
    }
    local.forEach((id) => seen.add(id));
  }
  if (cycles) warnings.push({ code: "cycle", level: "fail", message: `${cycles} assignment cycle(s) detected.` });

  const stack = connectionLevels(block);
  const summaries = [];
  let assignedStrings = 0;
  let orphanStrings = 0;
  let orphanBoxes = 0;
  let overloadedBoxes = 0;
  let overloadedCurrent = 0;
  let missingLevels = 0;

  for (let index = 0; index < stack.length; index += 1) {
    const level = stack[index];
    const instances = instancesForLevel(block, level);
    const parentLevel = stack[index + 1];
    const parentIds = parentLevel ? new Set(instancesForLevel(block, parentLevel).map((i) => i.id)) : new Set<string>();
    let assigned = 0;
    let orphans = 0;
    if (parentLevel) {
      for (const inst of instances) {
        if (parentIds.has(parentOf[inst.id] ?? "")) assigned += 1;
        else orphans += 1;
      }
    }
    let overloaded = 0;
    if (!isStringLevel(level)) {
      for (const inst of instances) {
        if (!("kind" in inst)) continue;
        const item = inst as ItsPlacedItem;
        const usedInputs = childrenOf(block, item.id).length;
        const usedCurrent = subtreeCurrent(block, item.id);
        const cap = capacityOf(block, item);
        const overIn = cap.inputs != null && usedInputs > cap.inputs;
        const overI = cap.current != null && usedCurrent > cap.current + 1e-6;
        if (overIn || overI) {
          overloaded += 1;
          if (overIn) {
            if (level.key === LEVEL_KEY_CB) overloadedBoxes += 1;
            warnings.push({
              code: level.key === LEVEL_KEY_CB ? "box_overload" : "input_overload",
              level: "fail",
              message: `${item.name} has ${usedInputs} inputs on ${cap.inputs} max.`,
              asset_id: item.id,
              level_id: level.id,
            });
          }
          if (overI) {
            overloadedCurrent += 1;
            warnings.push({
              code: "current_overload",
              level: "fail",
              message: `${item.name} carries ${usedCurrent.toFixed(1)} A on ${cap.current} A max.`,
              asset_id: item.id,
              level_id: level.id,
            });
          }
        }
      }
    }
    summaries.push({
      level_id: level.id,
      key: level.key,
      label: level.label,
      enabled: true,
      instance_count: instances.length,
      assigned,
      orphans,
      overloaded,
    });
    if (isStringLevel(level)) {
      assignedStrings = assigned;
      orphanStrings = orphans;
      if (orphans) {
        warnings.push({
          code: "orphan_strings",
          level: "warn",
          message: `${orphans} string(s) are not assigned to ${parentLevel?.label ?? "a parent"}.`,
          level_id: level.id,
        });
      }
    } else if (level.key === LEVEL_KEY_CB && parentLevel) {
      orphanBoxes = orphans;
      if (orphans) {
        warnings.push({
          code: "orphan_boxes",
          level: "warn",
          message: `${orphans} combiner box(es) are not assigned to ${parentLevel.label}.`,
          level_id: level.id,
        });
      }
    } else if (parentLevel && orphans) {
      warnings.push({
        code: "orphans",
        level: "warn",
        message: `${orphans} ${level.label} instance(s) have no ${parentLevel.label} parent.`,
        level_id: level.id,
      });
    }
  }

  for (const level of enabledLevels(block)) {
    if (isStringLevel(level)) continue;
    if (!instancesForLevel(block, level).length) {
      missingLevels += 1;
      warnings.push({
        code: "missing_level",
        level: "warn",
        message: `Level “${level.label}” is enabled but has no instances.`,
        level_id: level.id,
      });
    }
  }

  for (const [child, parent] of Object.entries(parentOf)) {
    if (!valid.has(child)) warnings.push({ code: "unknown_child", level: "warn", message: `Assignment references missing child ${child}.` });
    if (!valid.has(parent))
      warnings.push({
        code: "unknown_parent",
        level: "fail",
        message: `${child} is assigned to missing parent ${parent}.`,
        asset_id: child,
      });
  }

  if (!block.strings.length) {
    warnings.push({ code: "no_strings", level: "info", message: "No strings yet. Add tables or generate strings." });
  }

  const tol = block.placement_settings?.ns_tolerance_deg ?? DEFAULT_NS_TOLERANCE_DEG;
  for (const g of block.geo_trackers ?? []) {
    const dev = nsDeviationDeg(g.rotation_deg);
    if (dev > tol) {
      warnings.push({
        code: "tracker_not_ns",
        level: "warn",
        message: `Tracker ${g.type || g.id} axis is ${dev.toFixed(1)}° from N-S (tolerance ${tol}°). Rotation 0 = N-S, clockwise from north.`,
        asset_id: g.id,
      });
    }
  }
  for (const [kid, pose] of Object.entries(block.tracker_poses ?? {})) {
    const dev = nsDeviationDeg(pose.rotation_deg ?? 0);
    if (dev > tol) {
      warnings.push({
        code: "tracker_not_ns",
        level: "warn",
        message: `Tracker ${pose.name || kid} axis is ${dev.toFixed(1)}° from N-S.`,
        asset_id: kid,
      });
    }
  }

  return {
    block_id: block.id,
    table_count: itemsOf(block, "table").length,
    string_count: block.strings.length,
    string_box_count: itemsOf(block, "string_box").length,
    its_count: itemsOf(block, "its").length,
    assigned_strings: assignedStrings,
    orphan_strings: orphanStrings,
    orphan_boxes: orphanBoxes,
    overloaded_boxes: overloadedBoxes,
    overloaded_current: overloadedCurrent,
    cycles,
    missing_levels: missingLevels,
    levels: summaries,
    warnings,
  };
}
