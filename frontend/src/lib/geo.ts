import type { GeoTracker, ItsItemKind, ItsPlacedItem, ItsPlacementSettings, ItsPvBlock, ItsString, LayoutView, PlantCrs } from "../types/project";
import { axisUnit, widthUnit } from "./itsOrient";
import { placementSettingsOf } from "./itsSnap";

export function hasGeo(block: ItsPvBlock | null | undefined): boolean {
  return Boolean(block?.geo_trackers && block.geo_trackers.length);
}

export function geoAxisEnds(tracker: GeoTracker): { left: { x: number; y: number }; right: { x: number; y: number } } {
  const half = Math.max(tracker.length_m, 0) / 2;
  const [dx, dy] = axisUnit(tracker.rotation_deg, true);
  return {
    left: { x: tracker.x - dx * half, y: tracker.y - dy * half },
    right: { x: tracker.x + dx * half, y: tracker.y + dy * half },
  };
}

export function geoBBox(block: ItsPvBlock): { minX: number; minY: number; maxX: number; maxY: number } {
  const xs: number[] = [];
  const ys: number[] = [];
  for (const t of block.geo_trackers ?? []) {
    const hl = t.length_m / 2;
    const hw = t.width_m / 2;
    const [ux, uy] = axisUnit(t.rotation_deg, true);
    const [wx, wy] = widthUnit(t.rotation_deg, true);
    for (const sl of [-hl, hl]) {
      for (const sw of [-hw, hw]) {
        xs.push(t.x + sl * ux + sw * wx);
        ys.push(t.y + sl * uy + sw * wy);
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

export function symbolMetres(kind: ItsItemKind, settings?: ItsPlacementSettings | null): number {
  const s = placementSettingsOf(settings);
  if (kind === "its") return s.symbol_its_m;
  if (kind === "sectioning_box") return s.symbol_sb_m;
  return s.symbol_cb_m;
}

export function equipmentScreenSize(kind: ItsPlacedItem["kind"], zoom: number, block?: ItsPvBlock): { w: number; h: number } {
  if (block) {
    const metres = symbolMetres(kind, block.placement_settings);
    const { sx } = blockMetreScale(block);
    // Grid cells are anisotropic (width vs length). Size symbols with the E-W
    // (width) metre scale so CB/SB/ITS stay square and comparable to tracker width.
    const px = metres / (sx || 1);
    const aspect = kind === "its" ? 0.7 : 0.85;
    return { w: px, h: px * aspect };
  }
  const pxW = kind === "its" ? 96 : kind === "sectioning_box" ? 78 : 70;
  const pxH = kind === "its" ? 52 : 40;
  const z = Math.max(zoom, 0.04);
  return { w: pxW / z, h: pxH / z };
}

export function blockMetreScale(block: ItsPvBlock): { sx: number; sy: number } {
  if (hasGeo(block)) return { sx: 1, sy: 1 };
  const tracker = block.catalog.find((s) => s.kind === "tracker");
  const length = tracker?.table_length_m && tracker.table_length_m > 0 ? tracker.table_length_m : 64;
  const width = tracker?.table_width_m && tracker.table_width_m > 0 ? tracker.table_width_m : 2.4;
  return { sx: width / 12, sy: length / 22 };
}

export function fitAnyView(block: ItsPvBlock, width: number, height: number): LayoutView {
  if (hasGeo(block)) return fitGeoView(block, width, height);
  const xs: number[] = [];
  const ys: number[] = [];
  for (const item of block.items) {
    xs.push(item.x, item.x + 96);
    ys.push(item.y, item.y + 52);
  }
  for (const t of block.geo_trackers ?? []) {
    xs.push(t.x - t.length_m / 2, t.x + t.length_m / 2);
    ys.push(t.y - t.width_m / 2, t.y + t.width_m / 2);
  }
  for (const pose of Object.values(block.tracker_poses ?? {})) {
    xs.push(pose.x);
    ys.push(pose.y);
  }
  if (!xs.length) return { x: 40, y: 40, zoom: 1 };
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const pad = 96;
  const spanX = Math.max(maxX - minX, 80);
  const spanY = Math.max(maxY - minY, 80);
  const zoom = Math.min(2.4, Math.max(0.25, Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY)));
  return {
    x: width / 2 - zoom * ((minX + maxX) / 2),
    y: height / 2 - zoom * ((minY + maxY) / 2),
    zoom,
  };
}
