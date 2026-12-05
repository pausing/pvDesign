import { useEffect, useRef, useState, type MouseEvent, type WheelEvent } from "react";
import { useNavigate, useOutletContext, useParams, useSearchParams } from "react-router-dom";
import { AssetPropertiesPanel } from "../components/AssetPropertiesPanel";
import { DxfImportDialog } from "../components/DxfImportDialog";
import { GeoBoundary, GeoEquipment, GeoHud, GeoTrackers } from "../components/GeoCanvasLayer";
import { Button } from "../components/ui";
import {
  firstSpec,
  itemsOf,
  newItsItem,
  specById,
  stringsForTable,
} from "../lib/itsDesign";
import { clientToGeoWorld, fitGeoView, hasGeo } from "../lib/geo";
import { childrenOf } from "../lib/itsConnections";
import { listTrackers } from "../lib/itsTrackers";
import { ITS_ITEM_LABEL, ITS_KIND_COLOR } from "../lib/itsKinds";
import type { ItsItemKind, ItsPlacedItem } from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

type Tool = "select" | ItsItemKind;

export function ItsLayoutPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const { block, updateBlock, project, replaceProject } = useOutletContext<ItsOutletContext>();
  const svgRef = useRef<SVGSVGElement>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [selection, setSelection] = useState<string[]>([]);
  const [dxfOpen, setDxfOpen] = useState(false);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  const geo = hasGeo(block);
  const moved = useRef(false);
  const drag = useRef<{
    kind: "pan" | "item";
    id?: string;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  } | null>(null);

  const view = block.view ?? { x: 0, y: 0, zoom: 1 };
  const tables = itemsOf(block, "table");
  const boxes = itemsOf(block, "string_box");
  const sbs = itemsOf(block, "sectioning_box");
  const skids = itemsOf(block, "its");
  const stringCount = block.strings.length;
  const trackers = listTrackers(block);
  const selectedItem = selection.length === 1 ? block.items.find((i) => i.id === selection[0]) : null;

  const toggleSelect = (ids: string[], additive: boolean) => {
    setSelection((prev) => {
      if (!additive) return ids;
      const set = new Set(prev);
      ids.forEach((id) => {
        if (set.has(id)) set.delete(id);
        else set.add(id);
      });
      return [...set];
    });
  };

  useEffect(() => {
    const focus = search.get("focus");
    if (focus) toggleSelect([focus], false);
  }, [search]);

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
    updateBlock((current) => ({ ...current, view: { ...current.view, ...next } }));
  };

  const addItem = (kind: ItsItemKind, x: number, y: number) => {
    const specKind = kind === "table" ? "tracker" : kind === "node" ? "string_box" : kind;
    const spec = firstSpec(block, specKind);
    const count = itemsOf(block, kind).length + 1;
    const item = {
      ...newItsItem(kind, spec?.id ?? null, `${ITS_ITEM_LABEL[kind]} ${count}`),
      x,
      y,
    };
    updateBlock((current) => ({ ...current, items: [...current.items, item] }));
    setSelection([item.id]);
    setTool("select");
  };

  const patchItem = (id: string, patch: Partial<ItsPlacedItem>) => {
    updateBlock((current) => ({
      ...current,
      items: current.items.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    }));
  };

  const removeItem = (id: string) => {
    updateBlock((current) => ({
      ...current,
      items: current.items.filter((item) => item.id !== id),
    }));
    setSelection([]);
  };

  const onCanvasMouseDown = (e: MouseEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    moved.current = false;
    const world = clientToWorld(e);
    if (tool !== "select") {
      addItem(tool, world.x, world.y);
      return;
    }
    if (!e.shiftKey) setSelection([]);
    drag.current = { kind: "pan", startX: e.clientX, startY: e.clientY, origX: view.x, origY: view.y };
  };

  const onItemMouseDown = (e: MouseEvent, item: ItsPlacedItem) => {
    e.stopPropagation();
    moved.current = false;
    toggleSelect([item.id], e.shiftKey);
    drag.current = {
      kind: "item",
      id: item.id,
      startX: e.clientX,
      startY: e.clientY,
      origX: item.x,
      origY: item.y,
    };
  };

  const onMouseMove = (e: MouseEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.startX;
    const dy = e.clientY - d.startY;
    if (Math.abs(dx) + Math.abs(dy) > 3) moved.current = true;
    if (d.kind === "pan") {
      setView({ x: d.origX + dx, y: d.origY + dy });
    } else if (d.id) {
      patchItem(d.id, { x: d.origX + dx / view.zoom, y: d.origY + dy / view.zoom });
    }
  };

  const onMouseUp = () => {
    drag.current = null;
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

  const fitExtents = () => {
    const svg = svgRef.current;
    if (!svg || !geo) return;
    const rect = svg.getBoundingClientRect();
    setView(fitGeoView(block, rect.width, rect.height));
  };

  const usedOnBox = (boxId: string) => childrenOf(block, boxId).length;

  return (
    <div className="grid h-full min-h-0 grid-cols-1 lg:grid-cols-[1fr_340px]">
      <section className="flex min-h-0 flex-col border-b border-line lg:border-b-0 lg:border-r">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-3 py-2">
          {(
            [
              ["select", "Select"],
              ["table", "Add tables"],
              ["string_box", "Add string box"],
              ["its", "Add ITS"],
            ] as const
          ).map(([key, label]) => (
            <Button key={key} variant={tool === key ? "primary" : "default"} onClick={() => setTool(key)}>
              {label}
            </Button>
          ))}
          <Button onClick={() => setDxfOpen(true)}>Import DXF</Button>
          <Button onClick={() => id && navigate(`/layout-config/${id}/asset-list`)}>Assets list</Button>
          {geo ? (
            <Button onClick={fitExtents}>Fit to extents</Button>
          ) : null}
          <span className="ml-auto text-[12px] text-muted">
            {geo
              ? `${block.geo_trackers?.length ?? 0} geo trackers · ${boxes.length} boxes · ${skids.length} ITS · ${stringCount} strings`
              : `${tables.length} table fields · ${boxes.length} boxes · ${skids.length} ITS · ${stringCount} strings from geometry`}
          </span>
        </div>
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
                  selectedIds={new Set(selection)}
                  onTrackerDown={(e, tracker) => {
                    e.stopPropagation();
                    toggleSelect([tracker.id], e.shiftKey);
                  }}
                />
              ) : null}
              {geo
                ? null
                : tables.map((table) => {
                const tracker = specById(block, table.spec_id) ?? firstSpec(block, "tracker");
                const w = 28 * table.tables_per_row;
                const h = 18 * table.rows;
                const selected = selection.includes(table.id);
                return (
                  <g
                    key={table.id}
                    transform={`translate(${table.x} ${table.y})`}
                    onMouseDown={(e) => onItemMouseDown(e, table)}
                    className="cursor-pointer"
                  >
                    <rect
                      width={w}
                      height={h}
                      rx={4}
                      fill="#163326"
                      stroke={selected ? "#3dcc8c" : ITS_KIND_COLOR.table}
                      strokeWidth={selected ? 2 : 1}
                    />
                    {Array.from({ length: table.rows }).map((_, r) =>
                      Array.from({ length: table.tables_per_row }).map((__, c) => {
                        const tid = `${table.id}:r${r}c${c}`;
                        const hit = selection.includes(tid);
                        return (
                          <rect
                            key={`${r}-${c}`}
                            x={3 + c * 28}
                            y={3 + r * 18}
                            width={22}
                            height={12}
                            rx={1}
                            fill="#2a6b4c"
                            stroke={hit ? "#3dcc8c" : "transparent"}
                            strokeWidth={hit ? 1.5 : 0}
                            onMouseDown={(ev) => {
                              ev.stopPropagation();
                              toggleSelect([tid], ev.shiftKey);
                            }}
                          />
                        );
                      }),
                    )}
                    <text x={4} y={h + 12} fill="#8b93a7" fontSize={10}>
                      {table.name} · {stringsForTable(table, tracker)} str
                    </text>
                  </g>
                );
              })}
              {boxes.map((box) => {
                const spec = specById(block, box.spec_id);
                const used = usedOnBox(box.id);
                const cap = spec?.inputs ?? null;
                const overload = cap != null && used > cap;
                const selected = selection.includes(box.id);
                if (geo) {
                  return (
                    <GeoEquipment
                      key={box.id}
                      item={box}
                      zoom={view.zoom}
                      selected={selected}
                      label={box.name}
                      sub={`${used}/${cap ?? "∞"}`}
                      fill={overload ? "#3d1c1c" : "#1b2a3d"}
                      stroke={selected ? "#3dcc8c" : overload ? "#e05a5a" : ITS_KIND_COLOR.string_box}
                      onMouseDown={(e) => onItemMouseDown(e, box)}
                    />
                  );
                }
                return (
                  <g
                    key={box.id}
                    transform={`translate(${box.x} ${box.y})`}
                    onMouseDown={(e) => onItemMouseDown(e, box)}
                    className="cursor-pointer"
                  >
                    <rect
                      width={56}
                      height={36}
                      rx={4}
                      fill={overload ? "#3d1c1c" : "#1b2a3d"}
                      stroke={selected ? "#3dcc8c" : overload ? "#e05a5a" : ITS_KIND_COLOR.string_box}
                      strokeWidth={selected ? 2 : 1}
                    />
                    <text x={6} y={15} fill="#e8eaef" fontSize={10}>
                      {box.name}
                    </text>
                    <text x={6} y={28} fill="#8b93a7" fontSize={9}>
                      {used}/{cap ?? "∞"}
                    </text>
                  </g>
                );
              })}
              {skids.map((skid) => {
                const spec = specById(block, skid.spec_id);
                const selected = selection.includes(skid.id);
                if (geo) {
                  return (
                    <GeoEquipment
                      key={skid.id}
                      item={skid}
                      zoom={view.zoom}
                      selected={selected}
                      label={skid.name}
                      sub={`${spec?.inverter_count ?? "?"} inv`}
                      fill="#3d3216"
                      stroke={selected ? "#3dcc8c" : ITS_KIND_COLOR.its}
                      onMouseDown={(e) => onItemMouseDown(e, skid)}
                    />
                  );
                }
                return (
                  <g
                    key={skid.id}
                    transform={`translate(${skid.x} ${skid.y})`}
                    onMouseDown={(e) => onItemMouseDown(e, skid)}
                    className="cursor-pointer"
                  >
                    <rect
                      width={88}
                      height={52}
                      rx={5}
                      fill="#3d3216"
                      stroke={selected ? "#3dcc8c" : ITS_KIND_COLOR.its}
                      strokeWidth={selected ? 2 : 1}
                    />
                    <text x={8} y={18} fill="#e8eaef" fontSize={11}>
                      {skid.name}
                    </text>
                    <text x={8} y={34} fill="#8b93a7" fontSize={9}>
                      {spec?.inverter_count ?? "?"} inv · {spec?.transformer_mva ?? "?"} MVA
                    </text>
                  </g>
                );
              })}
            </g>
          </svg>
          {geo ? <GeoHud view={view} crs={project?.crs} cursor={cursor} block={block} /> : null}
        </div>
        {id ? (
          <DxfImportDialog
            open={dxfOpen}
            projectId={id}
            blockId={block.id}
            onClose={() => setDxfOpen(false)}
            onApplied={(next) => replaceProject(next)}
          />
        ) : null}
        <div className="flex items-center gap-2 border-t border-line px-3 py-2 text-[12px] text-muted">
          <span className="flex-1">
            {geo
              ? "Select any tracker or box for properties. Shift-click multi-select to offset. Trackers can be moved here; Optimize/Distribute still never move them."
              : "Select a tracker cell or box. Properties edit ID/name, X/Y (local metres), rotation, and parent. Shift-click for offset move."}
          </span>
          {selectedItem ? (
            <Button variant="danger" onClick={() => removeItem(selectedItem.id)}>
              Remove
            </Button>
          ) : null}
        </div>
      </section>

      <aside className="flex min-h-0 flex-col overflow-auto">
        {project ? (
          <AssetPropertiesPanel
            project={project}
            block={block}
            selectedIds={selection}
            onChange={(next) => updateBlock(() => next)}
            onOpenList={() => id && navigate(`/layout-config/${id}/asset-list`)}
          />
        ) : null}
        <ul className="max-h-48 shrink-0 space-y-1 overflow-auto border-t border-line px-4 py-3 text-[12px]">
          {trackers.slice(0, 8).map((unit) => (
            <li key={unit.id}>
              <button type="button" className="text-left hover:text-accent" onClick={() => setSelection([unit.id])}>
                {unit.name}
              </button>
            </li>
          ))}
          {boxes.map((box) => (
            <li key={box.id}>
              <button type="button" className="text-left hover:text-accent" onClick={() => setSelection([box.id])}>
                {box.name} · {usedOnBox(box.id)} in
              </button>
            </li>
          ))}
          {sbs.map((sb) => (
            <li key={sb.id}>
              <button type="button" className="text-left hover:text-accent" onClick={() => setSelection([sb.id])}>
                {sb.name}
              </button>
            </li>
          ))}
          {skids.map((skid) => (
            <li key={skid.id}>
              <button type="button" className="text-left hover:text-accent" onClick={() => setSelection([skid.id])}>
                {skid.name}
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}
