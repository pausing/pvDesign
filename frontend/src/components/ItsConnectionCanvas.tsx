import { useEffect, useMemo, useRef, useState, type MouseEvent, type WheelEvent } from "react";
import { Button } from "./ui";
import { GeoBoundary, GeoEquipment, GeoHud, GeoTrackers } from "./GeoCanvasLayer";
import { firstSpec, itemsOf, specById, stringsForTable } from "../lib/itsDesign";
import { clientToGeoWorld, fitGeoView, hasGeo } from "../lib/geo";
import { ITS_KIND_COLOR } from "../lib/itsKinds";
import {
  assignChildrenToParent,
  assetAnchor,
  capacityOf,
  childrenOf,
  connectionLevels,
  connectionOverlays,
  instancesForLevel,
  levelOfInstance,
  parentColor,
  parentOfMap,
  subtreeCurrent,
} from "../lib/itsConnections";
import {
  capacityMessage,
  expandTrackersToStrings,
  listTrackers,
  mixHex,
  rectHitsTracker,
  trackerCb,
  trackerFillColor,
  trackerSplit,
} from "../lib/itsTrackers";
import type { ItsElectricalLevel, ItsPlacedItem, ItsPvBlock, PlantCrs } from "../types/project";

type Drag =
  | { kind: "pan"; startX: number; startY: number; origX: number; origY: number }
  | { kind: "item"; id: string; startX: number; startY: number; origX: number; origY: number }
  | { kind: "lasso"; x0: number; y0: number; x1: number; y1: number };

export function ItsConnectionCanvas({
  block,
  onChange,
  onAutoAssign,
  onOptimize,
  onImportDxf,
  onDistribute,
  crs,
  busy,
  readOnly,
  focusId,
  onSelectionChange,
}: {
  block: ItsPvBlock;
  onChange: (next: ItsPvBlock) => void;
  onAutoAssign: (levelId: string | null) => void;
  onOptimize?: () => void;
  onImportDxf?: () => void;
  onDistribute?: (sel: { trackers: string[]; cbs: string[] }) => void;
  crs?: PlantCrs | null;
  busy?: boolean;
  readOnly?: boolean;
  focusId?: string | null;
  onSelectionChange?: (ids: string[]) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [selection, setSelection] = useState<string[]>([]);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const moved = useRef(false);
  const view = block.view ?? { x: 0, y: 0, zoom: 1 };
  const geo = hasGeo(block);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const tables = itemsOf(block, "table");
  const boxes = itemsOf(block, "string_box");
  const sbs = itemsOf(block, "sectioning_box");
  const skids = itemsOf(block, "its");
  const nodes = itemsOf(block, "node");
  const overlays = useMemo(() => connectionOverlays(block), [block]);
  const stack = connectionLevels(block);
  const parentOf = parentOfMap(block);
  const trackers = useMemo(() => listTrackers(block), [block]);
  const trackerIds = useMemo(() => new Set(trackers.map((t) => t.id)), [trackers]);
  const byTracker = useMemo(() => new Map(trackers.map((t) => [t.id, t])), [trackers]);

  const clientToWorld = (e: MouseEvent | WheelEvent) => {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const rect = svg.getBoundingClientRect();
    if (geo) return clientToGeoWorld(e.clientX, e.clientY, rect, view);
    return {
      x: (e.clientX - rect.left - view.x) / view.zoom,
      y: (e.clientY - rect.top - view.y) / view.zoom,
    };
  };

  const setView = (next: Partial<typeof view>) => {
    onChange({ ...block, view: { ...view, ...next } });
  };

  const toggleSelect = (ids: string[], additive: boolean) => {
    setSelection((prev) => {
      let next: string[];
      if (!additive) next = ids;
      else {
        const set = new Set(prev);
        ids.forEach((id) => {
          if (set.has(id)) set.delete(id);
          else set.add(id);
        });
        next = [...set];
      }
      return next;
    });
  };

  useEffect(() => {
    onSelectionChange?.(selection);
  }, [selection, onSelectionChange]);

  useEffect(() => {
    if (!focusId) return;
    toggleSelect([focusId], false);
    const unit = byTracker.get(focusId);
    const item = block.items.find((i) => i.id === focusId);
    const x = unit ? (unit.x0 + unit.x1) / 2 : item?.x;
    const y = unit ? (unit.y0 + unit.y1) / 2 : item?.y;
    if (x == null || y == null) return;
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const z = view.zoom || 1;
    if (geo) setView({ x: rect.width / 2 - z * x, y: rect.height / 2 + z * y, zoom: Math.max(z, 0.4) });
    else setView({ x: rect.width / 2 - z * x, y: rect.height / 2 - z * y });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusId]);

  const hitsInRect = (x0: number, y0: number, x1: number, y1: number) => {
    const minX = Math.min(x0, x1);
    const maxX = Math.max(x0, x1);
    const minY = Math.min(y0, y1);
    const maxY = Math.max(y0, y1);
    const hits: string[] = [];
    for (const unit of trackers) {
      if (rectHitsTracker(unit, minX, minY, maxX, maxY)) hits.push(unit.id);
    }
    for (const item of [...boxes, ...sbs, ...skids, ...nodes]) {
      const a = assetAnchor(item, block);
      if (a.x >= minX && a.x <= maxX && a.y >= minY && a.y <= maxY) hits.push(item.id);
    }
    return hits;
  };

  const selectedTrackers = selection.filter((id) => trackerIds.has(id));
  const selectedCbs = selection.filter((id) => boxes.some((b) => b.id === id));

  const assignTo = (parent: ItsPlacedItem, extraIds?: string[]) => {
    const ids = extraIds ?? selectedTrackers;
    if (!ids.length) {
      toggleSelect([parent.id], false);
      return;
    }
    const parentLevel = levelOfInstance(block, parent.id);
    const childIds = expandTrackersToStrings(block, ids);
    const children = childIds.filter((id) => {
      const childLevel = levelOfInstance(block, id);
      if (!childLevel || !parentLevel) return false;
      const ci = stack.findIndex((l) => l.id === childLevel.id);
      const pi = stack.findIndex((l) => l.id === parentLevel.id);
      return ci >= 0 && pi === ci + 1;
    });
    if (!children.length) {
      const higher = selection.filter((id) => {
        const childLevel = levelOfInstance(block, id);
        if (!childLevel || !parentLevel) return false;
        const ci = stack.findIndex((l) => l.id === childLevel.id);
        const pi = stack.findIndex((l) => l.id === parentLevel.id);
        return ci >= 0 && pi === ci + 1;
      });
      if (!higher.length) {
        toggleSelect([parent.id], false);
        return;
      }
      onChange(assignChildrenToParent(block, higher, parent.id));
      setSelection([]);
      return;
    }
    const msg = capacityMessage(block, parent, ids);
    if (msg) {
      const ok = window.confirm(`${msg}\n\nAssign anyway? Split strings only from the Table tab.`);
      if (!ok) {
        setNote(msg);
        return;
      }
    }
    onChange(assignChildrenToParent(block, children, parent.id));
    setSelection([]);
    setNote(null);
  };

  const onCanvasMouseDown = (e: MouseEvent<SVGSVGElement>) => {
    if (readOnly) return;
    if (e.button !== 0) return;
    moved.current = false;
    const world = clientToWorld(e);
    if (e.shiftKey) {
      setDrag({ kind: "lasso", x0: world.x, y0: world.y, x1: world.x, y1: world.y });
      return;
    }
    if (!e.shiftKey) toggleSelect([], false);
    setDrag({ kind: "pan", startX: e.clientX, startY: e.clientY, origX: view.x, origY: view.y });
  };

  const onItemMouseDown = (e: MouseEvent, item: ItsPlacedItem) => {
    e.stopPropagation();
    if (readOnly) return;
    moved.current = false;
    if (e.shiftKey) {
      toggleSelect([item.id], true);
      return;
    }
    assignTo(item);
    setDrag({ kind: "item", id: item.id, startX: e.clientX, startY: e.clientY, origX: item.x, origY: item.y });
  };

  const onMouseMove = (e: MouseEvent<SVGSVGElement>) => {
    if (!drag) return;
    if (drag.kind === "lasso") {
      const world = clientToWorld(e);
      setDrag({ ...drag, x1: world.x, y1: world.y });
      return;
    }
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved.current = true;
    if (drag.kind === "pan") setView({ x: drag.origX + dx, y: drag.origY + dy });
    else {
      onChange({
        ...block,
        items: block.items.map((item) =>
          item.id === drag.id ? { ...item, x: drag.origX + dx / view.zoom, y: drag.origY + dy / view.zoom } : item,
        ),
      });
    }
  };

  const onMouseUp = () => {
    if (drag?.kind === "lasso") {
      const hits = hitsInRect(drag.x0, drag.y0, drag.x1, drag.y1);
      toggleSelect(hits, true);
    }
    setDrag(null);
  };

  const onWheel = (e: WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    const factor = e.deltaY > 0 ? 0.92 : 1.08;
    const lo = geo ? 0.03 : 0.35;
    const hi = geo ? 40 : 2.4;
    const nextZoom = Math.min(hi, Math.max(lo, view.zoom * factor));
    if (geo && svgRef.current) {
      const rect = svgRef.current.getBoundingClientRect();
      const world = clientToGeoWorld(e.clientX, e.clientY, rect, view);
      setView({
        zoom: nextZoom,
        x: e.clientX - rect.left - nextZoom * world.x,
        y: e.clientY - rect.top + nextZoom * world.y,
      });
      return;
    }
    setView({ zoom: nextZoom });
  };

  const overloaded = (item: ItsPlacedItem) => {
    const cap = capacityOf(block, item);
    const used = childrenOf(block, item.id).length;
    const amps = subtreeCurrent(block, item.id);
    return (cap.inputs != null && used > cap.inputs) || (cap.current != null && amps > cap.current);
  };

  const orphan = (id: string, level: ItsElectricalLevel | null) => {
    if (!level) return false;
    const idx = stack.findIndex((l) => l.id === level.id);
    if (idx < 0 || idx === stack.length - 1) return false;
    const parentIds = new Set(instancesForLevel(block, stack[idx + 1]).map((i) => i.id));
    return !parentIds.has(parentOf[id] ?? "");
  };

  const lastTracker = selectedTrackers.length ? byTracker.get(selectedTrackers[selectedTrackers.length - 1]) : undefined;

  const selectRow = () => {
    if (!lastTracker) return;
    toggleSelect(
      trackers.filter((t) => t.fieldId === lastTracker.fieldId && t.row === lastTracker.row).map((t) => t.id),
      false,
    );
  };
  const selectColumn = () => {
    if (!lastTracker) return;
    toggleSelect(
      trackers.filter((t) => t.fieldId === lastTracker.fieldId && t.col === lastTracker.col).map((t) => t.id),
      false,
    );
  };
  const selectField = () => {
    if (!lastTracker) return;
    toggleSelect(
      trackers.filter((t) => t.fieldId === lastTracker.fieldId).map((t) => t.id),
      false,
    );
  };

  const unassignedCount = trackers.filter((t) => !trackerCb(block, t)).length;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <Button variant="primary" disabled={busy || readOnly} onClick={() => onAutoAssign(null)}>
          Auto-assign nearest
        </Button>
        {onDistribute ? (
          <Button disabled={busy || readOnly} onClick={() => onDistribute({ trackers: selectedTrackers, cbs: selectedCbs })}>
            Distribute trackers
          </Button>
        ) : null}
        {onOptimize ? (
          <Button disabled={busy} onClick={onOptimize}>
            Optimize
          </Button>
        ) : null}
        {onImportDxf ? (
          <Button disabled={busy} onClick={onImportDxf}>
            Import DXF
          </Button>
        ) : null}
        {geo ? (
          <Button
            disabled={busy}
            onClick={() => {
              const svg = svgRef.current;
              if (!svg) return;
              const rect = svg.getBoundingClientRect();
              setView(fitGeoView(block, rect.width, rect.height));
            }}
          >
            Fit to extents
          </Button>
        ) : null}
        {stack.slice(0, -1).map((level) => (
          <Button key={level.id} disabled={busy || readOnly} onClick={() => onAutoAssign(level.id)}>
            Auto {level.label}
          </Button>
        ))}
        <select
          className="rounded-md border border-line bg-raised px-2 py-1 text-[12px]"
          disabled={busy || readOnly || !selectedTrackers.length}
          defaultValue=""
          onChange={(e) => {
            const id = e.target.value;
            e.currentTarget.value = "";
            if (!id) return;
            if (id === "__none__") {
              onChange(assignChildrenToParent(block, expandTrackersToStrings(block, selectedTrackers), null));
              setSelection([]);
              return;
            }
            const box = boxes.find((b) => b.id === id) ?? block.items.find((i) => i.id === id);
            if (box) assignTo(box, selectedTrackers);
          }}
        >
          <option value="">Assign to CB…</option>
          {boxes.map((box) => {
            const cap = capacityOf(block, box);
            const used = childrenOf(block, box.id).length;
            return (
              <option key={box.id} value={box.id}>
                {box.name} · {used}/{cap.inputs ?? "∞"}
              </option>
            );
          })}
          <option value="__none__">Unassign</option>
        </select>
        <Button disabled={!lastTracker} onClick={selectRow}>
          Select row
        </Button>
        <Button disabled={!lastTracker} onClick={selectColumn}>
          Select column
        </Button>
        <Button disabled={!lastTracker} onClick={selectField}>
          Select field
        </Button>
        <span className="text-[11px] text-muted">
          Click trackers (shift-click, shift-drag lasso). Click a CB or pick one to assign all strings of
          the selection. Unassigned trackers are highlighted. {unassignedCount} unassigned.
        </span>
      </div>
      {note ? <p className="border-b border-line px-3 py-1.5 text-[12px] text-warn">{note}</p> : null}
      <div className="relative min-h-0 flex-1">
        <svg
          ref={svgRef}
          className="h-full w-full touch-none bg-ink"
          onMouseDown={onCanvasMouseDown}
          onMouseMove={(e) => {
            setCursor(clientToWorld(e));
            onMouseMove(e);
          }}
          onMouseUp={onMouseUp}
          onMouseLeave={() => {
            setCursor(null);
            onMouseUp();
          }}
          onWheel={onWheel}
        >
          <g
            transform={
              geo
                ? `translate(${view.x} ${view.y}) scale(${view.zoom}) scale(1,-1)`
                : `translate(${view.x} ${view.y}) scale(${view.zoom})`
            }
          >
            {geo ? <GeoBoundary ring={block.geo_boundary ?? []} /> : null}
            {geo ? (
              <GeoTrackers
                trackers={block.geo_trackers ?? []}
                selectedIds={new Set(selectedTrackers)}
                fillOf={(id) => {
                  const unit = byTracker.get(id);
                  if (!unit) return "#2a6b4c";
                  const cb = trackerCb(block, unit);
                  return trackerFillColor(cb, trackerSplit(block, unit), !cb);
                }}
                strokeOf={(id) => {
                  if (selectedTrackers.includes(id)) return "#e8eaef";
                  const unit = byTracker.get(id);
                  if (!unit) return ITS_KIND_COLOR.table;
                  const cb = trackerCb(block, unit);
                  if (!cb || trackerSplit(block, unit)) return "#e05a5a";
                  return mixHex("#0c0e12", parentColor(cb), 0.85);
                }}
                onTrackerDown={(e, tracker) => {
                  e.stopPropagation();
                  toggleSelect([tracker.id], e.shiftKey);
                }}
              />
            ) : null}
            {overlays.map((line, i) => (
              <polyline
                key={`${line.fromId}-${line.toId}-${i}`}
                fill="none"
                stroke={parentColor(line.parentId)}
                strokeWidth={geo ? Math.max(0.25, 1.4 / view.zoom) : 1.4}
                opacity={0.85}
                points={line.points.map((p) => `${p.x},${p.y}`).join(" ")}
              />
            ))}
            {geo
              ? null
              : tables.map((table) => {
                  const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
                  const w = 28 * table.tables_per_row;
                  const h = 18 * table.rows;
                  return (
                    <g key={table.id}>
                      <rect
                        x={table.x}
                        y={table.y}
                        width={w}
                        height={h}
                        rx={4}
                        fill="#0f1c16"
                        stroke="#2a6b4c"
                      />
                      <text
                        x={table.x + 4}
                        y={table.y + h + 12}
                        fill="#8b93a7"
                        fontSize={10}
                        className="cursor-pointer"
                        onMouseDown={(e) => {
                          e.stopPropagation();
                          const ids = trackers.filter((t) => t.fieldId === table.id).map((t) => t.id);
                          toggleSelect(ids, e.shiftKey);
                        }}
                      >
                        {table.name} · {stringsForTable(table, tracker)} str
                      </text>
                    </g>
                  );
                })}
            {geo
              ? null
              : trackers.map((unit) => {
                  const selected = selection.includes(unit.id);
                  const cb = trackerCb(block, unit);
                  const split = trackerSplit(block, unit);
                  const fill = trackerFillColor(cb, split, !cb);
                  const stroke = selected ? "#e8eaef" : !cb || split ? "#e05a5a" : mixHex("#0c0e12", parentColor(cb), 0.9);
                  return (
                    <rect
                      key={unit.id}
                      x={unit.x0}
                      y={unit.y0}
                      width={unit.x1 - unit.x0}
                      height={unit.y1 - unit.y0}
                      rx={1}
                      fill={fill}
                      stroke={stroke}
                      strokeWidth={selected ? 1.4 : split || !cb ? 1.1 : 0.6}
                      strokeDasharray={!cb ? "3 2" : undefined}
                      className="cursor-pointer"
                      onMouseDown={(e) => {
                        e.stopPropagation();
                        toggleSelect([unit.id], e.shiftKey);
                      }}
                    />
                  );
                })}
            {[...boxes, ...sbs, ...skids, ...nodes].map((item) => {
              const selected = selection.includes(item.id);
              const over = overloaded(item);
              const isOrphan = orphan(item.id, levelOfInstance(block, item.id));
              const w = item.kind === "its" ? 96 : item.kind === "sectioning_box" ? 78 : 70;
              const h = item.kind === "its" ? 52 : 40;
              const fill = over ? "#3d1c1c" : item.kind === "its" ? "#3d3216" : item.kind === "sectioning_box" ? "#2a1b3d" : "#1b2a3d";
              const stroke = selected ? "#3dcc8c" : over || isOrphan ? "#e05a5a" : item.kind === "string_box" ? parentColor(item.id) : ITS_KIND_COLOR[item.kind];
              const cap = capacityOf(block, item);
              const used = childrenOf(block, item.id).length;
              if (geo) {
                return (
                  <GeoEquipment
                    key={item.id}
                    item={item}
                    zoom={view.zoom}
                    selected={selected}
                    label={item.name}
                    sub={`${used}/${cap.inputs ?? "∞"}`}
                    fill={fill}
                    stroke={stroke}
                    onMouseDown={(e) => onItemMouseDown(e, item)}
                  />
                );
              }
              return (
                <g
                  key={item.id}
                  transform={`translate(${item.x} ${item.y})`}
                  onMouseDown={(e) => onItemMouseDown(e, item)}
                  className="cursor-pointer"
                >
                  <rect width={w} height={h} rx={4} fill={fill} stroke={stroke} strokeWidth={selected ? 2 : 1} />
                  <text x={6} y={14} fill="#e8eaef" fontSize={10}>
                    {item.name}
                  </text>
                  <text x={6} y={26} fill="#8b93a7" fontSize={9}>
                    {used}/{cap.inputs ?? "∞"} in
                  </text>
                  <text x={6} y={36} fill="#8b93a7" fontSize={8}>
                    {cap.current != null ? `${subtreeCurrent(block, item.id).toFixed(0)}/${cap.current} A` : ""}
                  </text>
                </g>
              );
            })}
            {drag?.kind === "lasso" ? (
              <rect
                x={Math.min(drag.x0, drag.x1)}
                y={Math.min(drag.y0, drag.y1)}
                width={Math.abs(drag.x1 - drag.x0)}
                height={Math.abs(drag.y1 - drag.y0)}
                fill="#3dcc8c22"
                stroke="#3dcc8c"
                strokeDasharray="4 3"
              />
            ) : null}
          </g>
        </svg>
        {geo ? <GeoHud view={view} crs={crs} cursor={cursor} block={block} /> : null}
      </div>
    </div>
  );
}
