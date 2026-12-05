import { hasGeo } from "./geo";
import { uid } from "./ids";
import type {
  ItsAssetKind,
  ItsAssetSpec,
  ItsAssignments,
  ItsDesign,
  ItsHierarchy,
  ItsHierarchyLevel,
  ItsHierarchyMove,
  ItsHierarchyType,
  ItsItemKind,
  ItsPlacedItem,
  ItsPvBlock,
  ItsString,
  ItsValidation,
  Project,
} from "../types/project";
import { EMPTY_ITS_SPEC_FIELDS } from "../types/project";
import {
  LEVEL_KEY_CB,
  LEVEL_KEY_SB,
  LEVEL_KEY_SKID,
  assignChildrenToParent,
  connectionLevels,
  defaultElectricalLevels,
  ensureElectricalLevels,
  instancesForLevel,
  isStringLevel,
  itemKindForLevel,
  parentOfMap,
  setParentOf,
  validateConnections,
} from "./itsConnections";

export function itsDesignOf(project: Project | null | undefined): ItsDesign {
  return project?.its_design ?? { blocks: [] };
}

export function findItsBlock(design: ItsDesign, blockId: string | undefined): ItsPvBlock | null {
  if (!blockId) return null;
  return design.blocks.find((b) => b.id === blockId) ?? null;
}

export function itemsOf(block: ItsPvBlock, kind: ItsItemKind): ItsPlacedItem[] {
  return block.items.filter((item) => item.kind === kind);
}

export function firstSpec(block: ItsPvBlock, kind: ItsAssetKind): ItsAssetSpec | undefined {
  return block.catalog.find((spec) => spec.kind === kind);
}

export function specById(block: ItsPvBlock, id: string | null | undefined): ItsAssetSpec | undefined {
  if (!id) return undefined;
  return block.catalog.find((spec) => spec.id === id);
}

export function stringsForTable(item: ItsPlacedItem, tracker?: ItsAssetSpec): number {
  const per = tracker?.strings_per_tracker && tracker.strings_per_tracker > 0 ? tracker.strings_per_tracker : 1;
  return item.rows * item.tables_per_row * per;
}

export function stringIdFor(tableId: string, index: number): string {
  return `${tableId}-s${String(index).padStart(3, "0")}`;
}

export function newItsSpec(kind: ItsAssetKind): ItsAssetSpec {
  return {
    id: uid(kind.slice(0, 3)),
    name: `New ${kind.replace("_", " ")}`,
    kind,
    ...EMPTY_ITS_SPEC_FIELDS,
  };
}

export function newItsItem(kind: ItsItemKind, specId: string | null, name: string): ItsPlacedItem {
  const prefix = kind === "string_box" ? "cb" : kind === "sectioning_box" ? "sec" : kind === "its" ? "its" : kind === "node" ? "node" : "tbl";
  const x = kind === "table" ? 48 : kind === "string_box" ? 420 : kind === "sectioning_box" ? 520 : 600;
  return {
    id: uid(prefix),
    name,
    kind,
    spec_id: specId,
    x,
    y: kind === "table" ? 48 : 80,
    rows: 4,
    tables_per_row: 8,
    sort_order: 0,
    rotation_deg: 0,
  };
}

export function sortItems<T extends { sort_order?: number; name: string; id: string }>(items: T[]): T[] {
  return [...items].sort((a, b) => (a.sort_order ?? 0) - (b.sort_order ?? 0) || a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
}

export function syncStringsFromTables(block: ItsPvBlock): ItsPvBlock {
  const stringSpec = firstSpec(block, "string");
  const existing = new Map(block.strings.map((s) => [s.id, s]));
  const nextStrings: ItsString[] = [];
  const valid = new Set<string>();

  const geoTrackers = block.geo_trackers ?? [];
  if (geoTrackers.length) {
    for (const tracker of geoTrackers) {
      const count = Math.max(1, tracker.strings || 1);
      const label = tracker.type || tracker.id;
      for (let index = 1; index <= count; index += 1) {
        const id = stringIdFor(tracker.id, index);
        valid.add(id);
        const prev = existing.get(id);
        nextStrings.push({
          id,
          name: prev?.name ?? `${label} · S${String(index).padStart(2, "0")}`,
          table_id: tracker.id,
          spec_id: prev?.spec_id ?? stringSpec?.id ?? null,
        });
      }
    }
  } else {
    for (const table of itemsOf(block, "table")) {
      const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
      const count = stringsForTable(table, tracker);
      for (let index = 1; index <= count; index += 1) {
        const id = stringIdFor(table.id, index);
        valid.add(id);
        const prev = existing.get(id);
        nextStrings.push({
          id,
          name: prev?.name ?? `${table.name} · S${String(index).padStart(2, "0")}`,
          table_id: table.id,
          spec_id: prev?.spec_id ?? stringSpec?.id ?? null,
        });
      }
    }
  }

  for (const string of block.strings) {
    if (valid.has(string.id)) continue;
    if (string.table_id) continue;
    nextStrings.push(string);
    valid.add(string.id);
  }

  const assetIds = new Set([...valid, ...block.items.map((item) => item.id)]);
  const parent_of: Record<string, string> = {};
  for (const [child, parent] of Object.entries(parentOfMap(block))) {
    if (assetIds.has(child) && assetIds.has(parent)) parent_of[child] = parent;
  }

  return setParentOf({ ...block, strings: nextStrings }, parent_of);
}

export const DEFAULT_HIERARCHY: ItsHierarchy = {
  modules_per_string: 28,
  strings_per_table: 2,
  table_count: 32,
  string_box_count: 8,
  sectioning_box_count: 0,
  its_count: 1,
  auto_assign: true,
  levels: [],
  electrical_levels: defaultElectricalLevels(true, 0),
};

export const HIERARCHY_TYPES: ItsHierarchyType[] = ["its", "string_box", "table", "string", "module"];

export const DEFAULT_TYPE_PARENT: Record<ItsHierarchyType, ItsHierarchyType | null> = {
  its: null,
  string_box: "its",
  table: "string_box",
  string: "table",
  module: "string",
};

export const HIERARCHY_TYPE_LABEL: Record<ItsHierarchyType, string> = {
  its: "ITS",
  string_box: "String box",
  table: "Table field",
  string: "Strings",
  module: "Modules",
};

export function defaultLevels(): ItsHierarchyLevel[] {
  return HIERARCHY_TYPES.map((kind) => ({ kind, parent_kind: DEFAULT_TYPE_PARENT[kind], order: 0 }));
}

export function ensureLevels(levels: ItsHierarchyLevel[] | undefined): ItsHierarchyLevel[] {
  const byKind = new Map((levels ?? []).map((level) => [level.kind, level]));
  return HIERARCHY_TYPES.map(
    (kind) => byKind.get(kind) ?? { kind, parent_kind: DEFAULT_TYPE_PARENT[kind], order: 0 },
  );
}

export function packGrid(count: number, prefer = 8): { rows: number; tables_per_row: number } {
  if (count <= 0) return { rows: 1, tables_per_row: 1 };
  if (count <= prefer) return { rows: 1, tables_per_row: count };
  for (let tpr = prefer; tpr >= 1; tpr -= 1) {
    if (count % tpr === 0) return { rows: count / tpr, tables_per_row: tpr };
  }
  return { rows: count, tables_per_row: 1 };
}

export function inferHierarchy(block: ItsPvBlock): ItsHierarchy {
  const tables = itemsOf(block, "table");
  const boxes = itemsOf(block, "string_box");
  const skids = itemsOf(block, "its");
  const tracker = firstSpec(block, "tracker");
  const string = firstSpec(block, "string");
  const tableCount = (block.geo_trackers?.length ?? 0) || tables.reduce((sum, t) => sum + t.rows * t.tables_per_row, 0);
  const existing = block.hierarchy ?? DEFAULT_HIERARCHY;
  const electrical = ensureElectricalLevels(block).map((level) => {
    if (level.key === LEVEL_KEY_CB) return { ...level, count: boxes.length || existing.string_box_count };
    if (level.key === LEVEL_KEY_SB) return { ...level, count: itemsOf(block, "sectioning_box").length || existing.sectioning_box_count || 0 };
    if (level.key === LEVEL_KEY_SKID) return { ...level, count: skids.length || existing.its_count };
    if (level.key === "string") return { ...level, count: block.strings.length };
    return level;
  });
  return {
    modules_per_string: string?.modules_in_series && string.modules_in_series > 0 ? string.modules_in_series : existing.modules_per_string,
    strings_per_table:
      tracker?.strings_per_tracker && tracker.strings_per_tracker > 0
        ? tracker.strings_per_tracker
        : existing.strings_per_table,
    table_count: tableCount || existing.table_count,
    string_box_count: boxes.length || existing.string_box_count,
    sectioning_box_count: itemsOf(block, "sectioning_box").length || existing.sectioning_box_count || 0,
    its_count: skids.length || existing.its_count,
    auto_assign: existing.auto_assign,
    levels: ensureLevels(existing.levels),
    electrical_levels: electrical,
  };
}

export function applyHierarchy(block: ItsPvBlock, hierarchy: ItsHierarchy): ItsPvBlock {
  const electrical =
    hierarchy.electrical_levels && hierarchy.electrical_levels.length
      ? hierarchy.electrical_levels
      : ensureElectricalLevels(block).map((level) => {
          if (level.key === LEVEL_KEY_CB) return { ...level, count: hierarchy.string_box_count };
          if (level.key === LEVEL_KEY_SKID) return { ...level, count: hierarchy.its_count };
          if (level.key === LEVEL_KEY_SB && hierarchy.sectioning_box_count)
            return { ...level, count: hierarchy.sectioning_box_count };
          return level;
        });
  const merged: ItsHierarchy = {
    ...hierarchy,
    levels: ensureLevels(hierarchy.levels?.length ? hierarchy.levels : block.hierarchy?.levels),
    electrical_levels: electrical,
    sectioning_box_count: hierarchy.sectioning_box_count ?? block.hierarchy?.sectioning_box_count ?? 0,
  };
  const catalog = block.catalog.map((spec) => {
    if (spec.kind === "string") return { ...spec, modules_in_series: merged.modules_per_string };
    if (spec.kind === "tracker") return { ...spec, strings_per_tracker: merged.strings_per_table };
    return spec;
  });
  const next: ItsPvBlock = { ...block, catalog, hierarchy: merged };
  const tracker = firstSpec(next, "tracker");
  const { rows, tables_per_row } = packGrid(merged.table_count);
  const existingTable = itemsOf(block, "table")[0];
  const tables = hasGeo(block)
    ? itemsOf(block, "table")
    : merged.table_count > 0
      ? [
          {
            id: existingTable?.id ?? "hier-tbl-001",
            name: existingTable?.name ?? "Table field",
            kind: "table" as const,
            spec_id: tracker?.id ?? existingTable?.spec_id ?? null,
            x: existingTable?.x ?? 48,
            y: existingTable?.y ?? 48,
            rows,
            tables_per_row,
            sort_order: existingTable?.sort_order ?? 0,
          },
        ]
      : [];
  const slots: Record<string, { x: number; y: number; dx: number; dy: number; prefix: string; label: string }> = {
    string_box: { x: 420, y: 56, dx: 80, dy: 56, prefix: "hier-cb", label: "CB" },
    sectioning_box: { x: 520, y: 64, dx: 90, dy: 60, prefix: "hier-sec", label: "SB" },
    its: { x: 640, y: 80, dx: 100, dy: 70, prefix: "hier-its", label: "ITS" },
    node: { x: 360, y: 200, dx: 80, dy: 56, prefix: "hier-node", label: "Node" },
  };
  const electricalItems: ItsPlacedItem[] = [];
  for (const level of [...electrical].sort((a, b) => a.order - b.order)) {
    if (isStringLevel(level) || !level.enabled) continue;
    const kind = itemKindForLevel(level) as ItsItemKind;
    if (!["string_box", "sectioning_box", "its", "node"].includes(kind)) continue;
    const spec = firstSpec(next, kind === "node" ? "string_box" : (kind as ItsAssetKind));
    const slot = slots[kind] ?? slots.node;
    const existing = block.items.filter((item) => item.kind === kind && (!item.level_id || item.level_id === level.id));
    electricalItems.push(
      ...resizeKind(existing, level.count, kind, `${slot.prefix}-${level.id.slice(0, 6)}`, level.label.split("(")[0].trim() || slot.label, spec?.id ?? null, slot.x, slot.y, slot.dx, slot.dy, level.id),
    );
  }
  let synced = syncStringsFromTables({ ...next, items: [...tables, ...electricalItems] });
  if (merged.auto_assign) {
    const parent_of: Record<string, string> = {};
    const stack = connectionLevels(synced);
    for (let i = 0; i < stack.length - 1; i += 1) {
      const children = instancesForLevel(synced, stack[i]);
      const parents = instancesForLevel(synced, stack[i + 1]);
      if (!children.length || !parents.length) continue;
      children.forEach((child, index) => {
        parent_of[child.id] = parents[index % parents.length].id;
      });
    }
    synced = setParentOf({ ...synced, hierarchy: merged }, parent_of);
  }
  return synced;
}

function resizeKind(
  existing: ItsPlacedItem[],
  count: number,
  kind: ItsItemKind,
  prefix: string,
  label: string,
  specId: string | null,
  baseX: number,
  baseY: number,
  dx = 80,
  dy = 56,
  levelId?: string,
): ItsPlacedItem[] {
  const next: ItsPlacedItem[] = [];
  const kept = sortItems(existing);
  for (let index = 0; index < count; index += 1) {
    const prev = kept[index];
    if (prev) {
      next.push({ ...prev, spec_id: specId ?? prev.spec_id, sort_order: prev.sort_order ?? index, level_id: levelId ?? prev.level_id });
      continue;
    }
    next.push({
      id: `${prefix}-${String(index + 1).padStart(3, "0")}`,
      name: `${label} ${String(index + 1).padStart(2, "0")}`,
      kind,
      spec_id: specId,
      x: baseX + (index % 4) * dx,
      y: baseY + Math.floor(index / 4) * dy,
      rows: 1,
      tables_per_row: 1,
      sort_order: index,
      level_id: levelId ?? null,
    });
  }
  return next;
}

export function validateItsBlock(block: ItsPvBlock): ItsValidation {
  return validateConnections(block);
}

export function replaceItsBlock(design: ItsDesign, block: ItsPvBlock): ItsDesign {
  const exists = design.blocks.some((b) => b.id === block.id);
  return {
    blocks: exists ? design.blocks.map((b) => (b.id === block.id ? block : b)) : [...design.blocks, block],
  };
}

export function assignStringsToBox(block: ItsPvBlock, stringIds: string[], boxId: string | null): ItsPvBlock {
  return assignChildrenToParent(block, stringIds, boxId);
}

export function assignBoxesToIts(block: ItsPvBlock, boxIds: string[], itsId: string | null): ItsPvBlock {
  return assignChildrenToParent(block, boxIds, itsId);
}

export function emptyAssignments(): ItsAssignments {
  return { parent_of: {}, string_to_box: {}, box_to_its: {} };
}

export function levelsOf(block: ItsPvBlock): ItsHierarchyLevel[] {
  return ensureLevels(block.hierarchy?.levels);
}

export function isDefaultTypeOrder(levels: ItsHierarchyLevel[]): boolean {
  return ensureLevels(levels).every((level) => level.parent_kind === DEFAULT_TYPE_PARENT[level.kind]);
}

export function validateHierarchyMove(block: ItsPvBlock, move: ItsHierarchyMove): string | null {
  if (!HIERARCHY_TYPES.includes(move.kind)) return "Unknown asset type.";
  if (move.parent_kind === move.kind) return "A type cannot sit under itself.";
  if (move.parent_kind && !HIERARCHY_TYPES.includes(move.parent_kind)) return "Unknown parent type.";
  const parents = new Map(levelsOf(block).map((level) => [level.kind, level.parent_kind]));
  let cursor = move.parent_kind;
  const seen = new Set<ItsHierarchyType>();
  while (cursor) {
    if (cursor === move.kind) return "That nest would create a cycle.";
    if (seen.has(cursor)) return "That nest would create a cycle.";
    seen.add(cursor);
    cursor = parents.get(cursor) ?? null;
  }
  return null;
}

export function moveHierarchyNode(block: ItsPvBlock, move: ItsHierarchyMove): ItsPvBlock {
  const reason = validateHierarchyMove(block, move);
  if (reason) throw new Error(reason);
  const levels = levelsOf(block);
  const siblings = [...levels]
    .filter((level) => level.parent_kind === move.parent_kind && level.kind !== move.kind)
    .sort((a, b) => a.order - b.order || a.kind.localeCompare(b.kind));
  const index = Math.max(0, Math.min(move.index ?? siblings.length, siblings.length));
  const ordered = siblings.map((level) => level.kind);
  ordered.splice(index, 0, move.kind);
  const order = new Map(ordered.map((kind, i) => [kind, i]));
  const nextLevels = levels.map((level) => ({
    ...level,
    parent_kind: level.kind === move.kind ? move.parent_kind : level.parent_kind,
    order: order.get(level.kind) ?? level.order,
  }));
  const hierarchy = block.hierarchy ?? DEFAULT_HIERARCHY;
  return { ...block, hierarchy: { ...hierarchy, levels: nextLevels } };
}
