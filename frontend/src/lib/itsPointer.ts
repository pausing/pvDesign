import type { ItsItemKind, ItsPlacedItem, ItsPvBlock } from "../types/project";
import { equipmentScreenSize } from "./geo";
import { assetAnchor } from "./itsConnections";

/** Smallest clickable radius on screen for CB/SB/ITS at any zoom. */
export const MIN_EQUIPMENT_HIT_PX = 16;

export type PointerMods = {
  alt?: boolean;
  shift?: boolean;
  ctrl?: boolean;
  meta?: boolean;
  /** MouseEvent.detail: 2 = double-click. */
  detail?: number;
};

export type EquipmentPointerAction = "select-children" | "drag" | "select";

export function wantsSelectChildren(mods: PointerMods): boolean {
  return Boolean(mods.alt) || (mods.detail ?? 1) >= 2;
}

export function equipmentPointerAction(mode: "grouping" | "placement" | "preview", mods: PointerMods): EquipmentPointerAction {
  if (wantsSelectChildren(mods) && !mods.shift && !mods.ctrl && !mods.meta) return "select-children";
  if (mode === "placement") return "drag";
  return "select";
}

export function equipmentHitSize(
  kind: ItsPlacedItem["kind"],
  zoom: number,
  block?: ItsPvBlock,
): { w: number; h: number } {
  const drawn = equipmentScreenSize(kind, zoom, block);
  const min = (2 * MIN_EQUIPMENT_HIT_PX) / Math.max(zoom, 0.04);
  return { w: Math.max(drawn.w, min), h: Math.max(drawn.h, min) };
}

export function pointHitsEquipment(
  x: number,
  y: number,
  item: ItsPlacedItem,
  block: ItsPvBlock,
  zoom: number,
): boolean {
  const a = assetAnchor(item, block);
  const { w, h } = equipmentHitSize(item.kind, zoom, block);
  return Math.abs(x - a.x) <= w / 2 && Math.abs(y - a.y) <= h / 2;
}

export function hitEquipmentAt(
  x: number,
  y: number,
  items: ItsPlacedItem[],
  block: ItsPvBlock,
  zoom: number,
): ItsPlacedItem | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    if (pointHitsEquipment(x, y, items[i], block, zoom)) return items[i];
  }
  return null;
}

export function isBoxKind(kind: ItsItemKind | string): boolean {
  return kind === "string_box" || kind === "sectioning_box" || kind === "its";
}
