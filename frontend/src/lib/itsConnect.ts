import type { ItsPlacedItem, ItsPvBlock } from "../types/project";
import {
  capacityOf,
  childrenOf,
  connectionLevels,
  instancesForLevel,
  isStringLevel,
  levelOfInstance,
  parentOfMap,
  subtreeCurrent,
} from "./itsConnections";
import { expandTrackersToStrings, listTrackers } from "./itsTrackers";

export type ConnectPlan = {
  childIds: string[];
  parentId: string | null;
  valid: boolean;
  reason: string;
  usedInputs: number;
  maxInputs: number | null;
  usedCurrent: number;
  maxCurrent: number | null;
  overCapacity: boolean;
  stringCount: number;
};

export function expandSelection(block: ItsPvBlock, ids: string[]): string[] {
  return expandTrackersToStrings(block, ids).filter((id) => {
    if (block.strings.some((s) => s.id === id)) return true;
    if (block.items.some((i) => i.id === id)) return true;
    return false;
  });
}

function stackIndex(block: ItsPvBlock, assetId: string): number {
  const level = levelOfInstance(block, assetId);
  if (!level) return -1;
  return connectionLevels(block).findIndex((l) => l.id === level.id);
}

export function compatibleParent(block: ItsPvBlock, childId: string, parentId: string): boolean {
  const ci = stackIndex(block, childId);
  const pi = stackIndex(block, parentId);
  return ci >= 0 && pi === ci + 1;
}

export function validParents(block: ItsPvBlock, childIds: string[]): ItsPlacedItem[] {
  if (!childIds.length) return [];
  const stack = connectionLevels(block);
  let parentIds: string[] | null = null;
  for (const child of childIds) {
    const ci = stackIndex(block, child);
    if (ci < 0 || ci + 1 >= stack.length) return [];
    const hop = instancesForLevel(block, stack[ci + 1]).map((inst) => inst.id);
    parentIds = parentIds ? parentIds.filter((id) => hop.includes(id)) : hop;
    if (!parentIds.length) return [];
  }
  const allowed = new Set(parentIds ?? []);
  return block.items.filter((item) => allowed.has(item.id));
}

export function stringCountOf(block: ItsPvBlock, ids: string[]): number {
  const strings = new Set(block.strings.map((s) => s.id));
  const parentOf = parentOfMap(block);
  const seen = new Set<string>();
  let count = 0;
  const walk = (assetId: string) => {
    if (seen.has(assetId)) return;
    seen.add(assetId);
    if (strings.has(assetId)) {
      count += 1;
      return;
    }
    for (const [child, parent] of Object.entries(parentOf)) {
      if (parent === assetId) walk(child);
    }
  };
  ids.forEach((id) => walk(id));
  return count;
}

export function planConnect(block: ItsPvBlock, selection: string[], parentId: string | null): ConnectPlan {
  const children = expandSelection(block, selection);
  const empty = (): ConnectPlan => ({
    childIds: children,
    parentId,
    valid: false,
    reason: "Select assets to connect.",
    usedInputs: 0,
    maxInputs: null,
    usedCurrent: 0,
    maxCurrent: null,
    overCapacity: false,
    stringCount: 0,
  });
  if (!children.length) return empty();
  if (!parentId) {
    return {
      childIds: children,
      parentId: null,
      valid: true,
      reason: "",
      usedInputs: 0,
      maxInputs: null,
      usedCurrent: 0,
      maxCurrent: null,
      overCapacity: false,
      stringCount: stringCountOf(block, children),
    };
  }
  const parent = block.items.find((i) => i.id === parentId);
  if (!parent) {
    return { ...empty(), reason: "Unknown parent asset.", stringCount: stringCountOf(block, children) };
  }
  const compatible = children.filter((id) => compatibleParent(block, id, parentId));
  if (!compatible.length) {
    return {
      ...empty(),
      childIds: children,
      valid: false,
      reason: "Parent is not at the next hierarchy level for this selection.",
      stringCount: stringCountOf(block, children),
    };
  }
  const cap = capacityOf(block, parent);
  const moving = new Set(compatible);
  const existing = childrenOf(block, parent.id).filter((id) => !moving.has(id));
  const usedInputs = existing.length + compatible.length;
  const usedCurrent =
    existing.reduce((sum, id) => sum + subtreeCurrent(block, id), 0) +
    compatible.reduce((sum, id) => sum + subtreeCurrent(block, id), 0);
  const over =
    (cap.inputs != null && usedInputs > cap.inputs) || (cap.current != null && usedCurrent > cap.current + 1e-6);
  const parts: string[] = [];
  if (cap.inputs != null && usedInputs > cap.inputs) parts.push(`${usedInputs}/${cap.inputs} inputs`);
  if (cap.current != null && usedCurrent > cap.current + 1e-6)
    parts.push(`${usedCurrent.toFixed(1)}/${cap.current} A`);
  return {
    childIds: compatible,
    parentId,
    valid: true,
    reason: over ? `${parent.name} would exceed capacity (${parts.join(", ")}).` : "",
    usedInputs,
    maxInputs: cap.inputs,
    usedCurrent,
    maxCurrent: cap.current,
    overCapacity: over,
    stringCount: stringCountOf(block, compatible),
  };
}

export function unconnectedIds(block: ItsPvBlock): string[] {
  const stack = connectionLevels(block);
  const parentOf = parentOfMap(block);
  const out: string[] = [];
  for (let index = 0; index < stack.length - 1; index += 1) {
    const level = stack[index];
    const parentIds = new Set(instancesForLevel(block, stack[index + 1]).map((i) => i.id));
    if (isStringLevel(level)) {
      for (const unit of listTrackers(block)) {
        if (!unit.stringIds.length || !unit.stringIds.every((sid) => parentIds.has(parentOf[sid] ?? ""))) {
          out.push(unit.id);
        }
      }
    } else {
      for (const inst of instancesForLevel(block, level)) {
        if (!parentIds.has(parentOf[inst.id] ?? "")) out.push(inst.id);
      }
    }
  }
  return out;
}

export function selectionStats(block: ItsPvBlock, ids: string[]): { assets: number; strings: number } {
  const expanded = expandSelection(block, ids);
  return { assets: ids.length, strings: stringCountOf(block, expanded.length ? expanded : ids) };
}

export function idsOfType(block: ItsPvBlock, kind: "tracker" | "string_box" | "sectioning_box" | "its"): string[] {
  if (kind === "tracker") return listTrackers(block).map((t) => t.id);
  return block.items.filter((i) => i.kind === kind).map((i) => i.id);
}

export function liveCapacityLabel(block: ItsPvBlock, parentId: string): string {
  const parent = block.items.find((i) => i.id === parentId);
  if (!parent) return "";
  const cap = capacityOf(block, parent);
  const used = childrenOf(block, parent.id).length;
  return `${used} / ${cap.inputs ?? "∞"}`;
}
