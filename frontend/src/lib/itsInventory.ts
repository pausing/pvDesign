import { hasGeo } from "./geo";
import { assignChildrenToParent, parentOfMap, recomputeStringStarts } from "./itsConnections";
import { firstSpec, itemsOf, specById, syncStringsFromTables } from "./itsDesign";
import { expandTrackersToStrings, listTrackers } from "./itsTrackers";
import type {
  CoordSpace,
  ItsPlacedItem,
  ItsPvBlock,
  PlantAssetRow,
  PlantAssetType,
  PlantCrs,
  Project,
  TrackerPose,
} from "../types/project";

export const PLANT_ASSET_TYPES: PlantAssetType[] = ["tracker", "string_box", "sectioning_box", "its"];

export const PLANT_ASSET_LABEL: Record<PlantAssetType, string> = {
  tracker: "Tracker",
  string_box: "Combiner box",
  sectioning_box: "Sectioning box",
  its: "ITS / skid",
};

export function defaultCoordSpace(project: Project | null | undefined): CoordSpace {
  return project?.crs?.epsg ? "crs" : "local";
}

function scaleOf(block: ItsPvBlock): { sx: number; sy: number } {
  if (hasGeo(block)) return { sx: 1, sy: 1 };
  const tracker = firstSpec(block, "tracker");
  const length = tracker?.table_length_m && tracker.table_length_m > 0 ? tracker.table_length_m : 64;
  const width = tracker?.table_width_m && tracker.table_width_m > 0 ? tracker.table_width_m : 2.4;
  return { sx: length / 22, sy: width / 12 };
}

function toLocal(x: number, y: number, sx: number, sy: number) {
  return { x: x * sx, y: y * sy };
}

function toCanvas(x: number, y: number, sx: number, sy: number) {
  return { x: x / (sx || 1), y: y / (sy || 1) };
}

function toCrs(x: number, y: number, crs?: PlantCrs | null) {
  if (!crs) return { x, y };
  return { x: crs.origin_x + x, y: crs.origin_y + y };
}

function fromCrs(x: number, y: number, crs?: PlantCrs | null) {
  if (!crs) return { x, y };
  return { x: x - crs.origin_x, y: y - crs.origin_y };
}

function parentOfAsset(block: ItsPvBlock, id: string, stringIds: string[]): string | null {
  const parentOf = parentOfMap(block);
  if (parentOf[id]) return parentOf[id];
  const parents = new Set(stringIds.map((sid) => parentOf[sid]).filter(Boolean));
  return parents.size === 1 ? [...parents][0] : null;
}

function nameOf(block: ItsPvBlock, id: string | null): string | null {
  if (!id) return null;
  return block.items.find((i) => i.id === id)?.name ?? block.geo_trackers?.find((g) => g.id === id)?.type ?? id;
}

export function listBlockAssets(block: ItsPvBlock, project: Project): PlantAssetRow[] {
  const { sx, sy } = scaleOf(block);
  const crs = project.crs;
  const rows: PlantAssetRow[] = [];
  for (const unit of listTrackers(block)) {
    const cx = (unit.x0 + unit.x1) / 2;
    const cy = (unit.y0 + unit.y1) / 2;
    let local = toLocal(cx, cy, sx, sy);
    let length: number | null = null;
    let width: number | null = null;
    let trackerType = "";
    if (unit.geo) {
      const geo = (block.geo_trackers ?? []).find((t) => t.id === unit.id);
      if (geo) {
        local = { x: geo.x, y: geo.y };
        length = geo.length_m;
        width = geo.width_m;
        trackerType = geo.type;
      }
    } else {
      const spec = firstSpec(block, "tracker");
      length = spec?.table_length_m ?? 64;
      width = spec?.table_width_m ?? 2.4;
    }
    const parentId = parentOfAsset(block, unit.id, unit.stringIds);
    const crsxy = toCrs(local.x, local.y, crs);
    rows.push({
      id: unit.id,
      type: "tracker",
      name: unit.name,
      pv_block: block.name,
      pv_block_id: block.id,
      x_local: local.x,
      y_local: local.y,
      x_crs: crsxy.x,
      y_crs: crsxy.y,
      rotation_deg: unit.rotationDeg,
      length_m: length,
      width_m: width,
      strings: unit.stringIds.length,
      tracker_type: trackerType,
      parent_id: parentId,
      parent_name: nameOf(block, parentId),
      max_inputs: null,
      max_current_a: null,
      spec_id: null,
      field_id: unit.fieldId,
    });
  }
  for (const kind of ["string_box", "sectioning_box", "its"] as const) {
    for (const item of itemsOf(block, kind)) {
      const local = hasGeo(block) ? { x: item.x, y: item.y } : toLocal(item.x, item.y, sx, sy);
      const crsxy = toCrs(local.x, local.y, crs);
      const spec = specById(block, item.spec_id);
      const parentId = parentOfAsset(block, item.id, []);
      rows.push({
        id: item.id,
        type: kind,
        name: item.name,
        pv_block: block.name,
        pv_block_id: block.id,
        x_local: local.x,
        y_local: local.y,
        x_crs: crsxy.x,
        y_crs: crsxy.y,
        rotation_deg: item.rotation_deg ?? 0,
        length_m: null,
        width_m: null,
        strings: null,
        tracker_type: "",
        parent_id: parentId,
        parent_name: nameOf(block, parentId),
        max_inputs: item.max_inputs ?? spec?.inputs ?? null,
        max_current_a: item.max_current_a ?? spec?.max_current_a ?? null,
        spec_id: item.spec_id,
        field_id: null,
      });
    }
  }
  return rows;
}

export function listProjectAssets(project: Project): PlantAssetRow[] {
  return (project.its_design?.blocks ?? []).flatMap((b) => listBlockAssets(b, project));
}

export function parentChoices(block: ItsPvBlock): { id: string; name: string; type: string }[] {
  return block.items
    .filter((i) => i.kind === "string_box" || i.kind === "sectioning_box" || i.kind === "its")
    .map((i) => ({ id: i.id, name: i.name, type: i.kind }));
}

export type AssetPatch = {
  name?: string;
  x?: number | null;
  y?: number | null;
  rotation_deg?: number | null;
  coord_space?: CoordSpace;
  tracker_type?: string;
  strings?: number | null;
  length_m?: number | null;
  width_m?: number | null;
  parent_id?: string | null;
  clear_parent?: boolean;
  max_inputs?: number | null;
  max_current_a?: number | null;
};

function importXy(x: number, y: number, space: CoordSpace, crs?: PlantCrs | null) {
  return space === "crs" ? fromCrs(x, y, crs) : { x, y };
}

function currentLocal(row: PlantAssetRow): { x: number; y: number } {
  return { x: row.x_local ?? 0, y: row.y_local ?? 0 };
}

export function applyBlockAssetPatch(
  block: ItsPvBlock,
  project: Project,
  assetId: string,
  patch: AssetPatch,
): ItsPvBlock {
  const space = patch.coord_space ?? "local";
  const { sx, sy } = scaleOf(block);
  const row = listBlockAssets(block, project).find((r) => r.id === assetId);
  if (!row) return block;
  let working = block;
  const geo = (working.geo_trackers ?? []).find((g) => g.id === assetId);
  const item = working.items.find((i) => i.id === assetId);
  const unit = listTrackers(working).find((t) => t.id === assetId);

  let local: { x: number; y: number } | null = null;
  if (patch.x != null || patch.y != null) {
    const cur = currentLocal(row);
    const shown = space === "crs" ? toCrs(cur.x, cur.y, project.crs) : cur;
    local = importXy(patch.x ?? shown.x, patch.y ?? shown.y, space, project.crs);
  }

  if (geo) {
    working = {
      ...working,
      geo_trackers: (working.geo_trackers ?? []).map((g) =>
        g.id !== assetId
          ? g
          : {
              ...g,
              type: patch.tracker_type ?? patch.name ?? g.type,
              x: local?.x ?? g.x,
              y: local?.y ?? g.y,
              rotation_deg: patch.rotation_deg ?? g.rotation_deg,
              length_m: patch.length_m ?? g.length_m,
              width_m: patch.width_m ?? g.width_m,
              strings: patch.strings && patch.strings > 0 ? patch.strings : g.strings,
            },
      ),
    };
    if (patch.strings != null) working = syncStringsFromTables(working);
  } else if (unit) {
    const poses = { ...(working.tracker_poses ?? {}) };
    const curPose = poses[assetId];
    const cx = (unit.x0 + unit.x1) / 2;
    const cy = (unit.y0 + unit.y1) / 2;
    const canvas = local ? toCanvas(local.x, local.y, sx, sy) : { x: cx, y: cy };
    const next: TrackerPose = {
      x: canvas.x,
      y: canvas.y,
      rotation_deg: patch.rotation_deg ?? curPose?.rotation_deg ?? unit.rotationDeg,
      name: patch.name ?? curPose?.name ?? null,
    };
    const moved = Math.abs(canvas.x - cx) > 1e-4 || Math.abs(canvas.y - cy) > 1e-4;
    const rotated = Math.abs((next.rotation_deg ?? 0) - unit.rotationDeg) > 1e-4;
    const renamed = Boolean(next.name && next.name !== unit.name);
    if (moved || rotated || renamed || curPose) poses[assetId] = next;
    working = { ...working, tracker_poses: poses };
    if (patch.length_m != null || patch.width_m != null || patch.strings != null) {
      const spec = firstSpec(working, "tracker");
      if (spec) {
        working = {
          ...working,
          catalog: working.catalog.map((s) =>
            s.id !== spec.id
              ? s
              : {
                  ...s,
                  table_length_m: patch.length_m ?? s.table_length_m,
                  table_width_m: patch.width_m ?? s.table_width_m,
                  strings_per_tracker: patch.strings ?? s.strings_per_tracker,
                },
          ),
        };
        if (patch.strings != null) working = syncStringsFromTables(working);
      }
    }
  } else if (item) {
    const canvas = local ? (hasGeo(working) ? local : toCanvas(local.x, local.y, sx, sy)) : { x: item.x, y: item.y };
    working = {
      ...working,
      items: working.items.map((i) =>
        i.id !== assetId
          ? i
          : {
              ...i,
              name: patch.name ?? i.name,
              x: canvas.x,
              y: canvas.y,
              rotation_deg: patch.rotation_deg ?? i.rotation_deg,
              max_inputs: patch.max_inputs !== undefined ? patch.max_inputs : i.max_inputs,
              max_current_a: patch.max_current_a !== undefined ? patch.max_current_a : i.max_current_a,
            },
      ),
    };
  }

  if (patch.clear_parent) {
    const kids = row.type === "tracker" ? expandTrackersToStrings(working, [assetId]) : [assetId];
    working = assignChildrenToParent(working, kids, null);
  } else if (patch.parent_id !== undefined) {
    const kids = row.type === "tracker" ? expandTrackersToStrings(working, [assetId]) : [assetId];
    working = assignChildrenToParent(working, kids, patch.parent_id);
  }
  return recomputeStringStarts(working);
}

export function applyProjectAssetPatch(project: Project, assetId: string, patch: AssetPatch): Project {
  const blocks = project.its_design?.blocks ?? [];
  return {
    ...project,
    its_design: {
      blocks: blocks.map((block) => {
        if (!listBlockAssets(block, project).some((r) => r.id === assetId)) return block;
        return applyBlockAssetPatch(block, project, assetId, patch);
      }),
    },
  };
}

export function offsetProjectAssets(project: Project, ids: string[], dx: number, dy: number): Project {
  let next = project;
  for (const id of ids) {
    const row = listProjectAssets(next).find((r) => r.id === id);
    if (!row) continue;
    next = applyProjectAssetPatch(next, id, {
      x: (row.x_local ?? 0) + dx,
      y: (row.y_local ?? 0) + dy,
      coord_space: "local",
    });
  }
  return next;
}

export function displayXY(row: PlantAssetRow, space: CoordSpace): { x: number; y: number } {
  if (space === "crs") return { x: row.x_crs ?? 0, y: row.y_crs ?? 0 };
  return { x: row.x_local ?? 0, y: row.y_local ?? 0 };
}

export function assetKindOf(item: ItsPlacedItem): PlantAssetType | "table" | "node" {
  if (item.kind === "string_box" || item.kind === "sectioning_box" || item.kind === "its") return item.kind;
  return item.kind;
}
