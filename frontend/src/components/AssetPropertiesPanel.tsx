import { useMemo, useState } from "react";
import { Button, Field, NumInput, TextInput } from "./ui";
import {
  PLANT_ASSET_LABEL,
  applyBlockAssetPatch,
  defaultCoordSpace,
  displayXY,
  listBlockAssets,
  parentChoices,
  type AssetPatch,
} from "../lib/itsInventory";
import type { CoordSpace, ItsPvBlock, Project } from "../types/project";

export function AssetPropertiesPanel({
  project,
  block,
  selectedIds,
  onChange,
  onOpenList,
}: {
  project: Project;
  block: ItsPvBlock;
  selectedIds: string[];
  onChange: (next: ItsPvBlock) => void;
  onOpenList?: () => void;
}) {
  const hasCrs = Boolean(project.crs?.epsg);
  const [space, setSpace] = useState<CoordSpace>(() => defaultCoordSpace(project));
  const [dx, setDx] = useState<number | null>(0);
  const [dy, setDy] = useState<number | null>(0);
  const rows = useMemo(() => listBlockAssets(block, project), [block, project]);
  const selected = rows.filter((r) => selectedIds.includes(r.id));
  const parents = parentChoices(block);

  const patch = (id: string, next: AssetPatch) => {
    onChange(applyBlockAssetPatch(block, project, id, { ...next, coord_space: space }));
  };

  const applyOffset = () => {
    let next = block;
    for (const row of selected) {
      next = applyBlockAssetPatch(next, project, row.id, {
        x: (row.x_local ?? 0) + (dx ?? 0),
        y: (row.y_local ?? 0) + (dy ?? 0),
        coord_space: "local",
      });
    }
    onChange(next);
  };

  if (!selected.length) {
    return (
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-4">
        <h3 className="text-[13px] font-medium">Properties</h3>
        <p className="text-[12px] text-muted">
          Select a tracker, combiner, sectioning box, or ITS on the canvas. Edits apply immediately
          and cable lengths update.
        </p>
        {onOpenList ? (
          <Button onClick={onOpenList}>Open assets list</Button>
        ) : null}
      </div>
    );
  }

  if (selected.length > 1) {
    return (
      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-4">
        <h3 className="text-[13px] font-medium">Selection · {selected.length} assets</h3>
        <p className="text-[12px] text-muted">Offset move in {space === "crs" ? "CRS metres" : "local metres"}.</p>
        <div className="grid grid-cols-2 gap-2">
          <Field label="dX">
            <NumInput value={dx} step={0.1} onChange={setDx} />
          </Field>
          <Field label="dY">
            <NumInput value={dy} step={0.1} onChange={setDy} />
          </Field>
        </div>
        <Button variant="primary" onClick={applyOffset}>
          Move selection
        </Button>
        <ul className="max-h-40 overflow-auto text-[11px] text-muted">
          {selected.map((r) => (
            <li key={r.id}>
              {PLANT_ASSET_LABEL[r.type]} · {r.name}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  const row = selected[0];
  const xy = displayXY(row, hasCrs ? space : "local");
  const xLabel = hasCrs && space === "crs" ? "Easting (CRS)" : "X (m local)";
  const yLabel = hasCrs && space === "crs" ? "Northing (CRS)" : "Y (m local)";

  return (
    <div className="min-h-0 flex-1 space-y-3 overflow-auto p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[13px] font-medium">Properties</h3>
        <span className="rounded-full bg-raised px-2 py-0.5 text-[11px] text-muted">
          {PLANT_ASSET_LABEL[row.type]}
        </span>
      </div>
      {hasCrs ? (
        <div className="flex gap-1">
          <Button variant={space === "crs" ? "primary" : "default"} onClick={() => setSpace("crs")}>
            CRS
          </Button>
          <Button variant={space === "local" ? "primary" : "default"} onClick={() => setSpace("local")}>
            Local m
          </Button>
        </div>
      ) : (
        <p className="text-[11px] text-muted">Grid plant — coordinates in local metres.</p>
      )}
      <Field label="ID">
        <TextInput value={row.id} onChange={() => undefined} disabled />
      </Field>
      <Field label="Name">
        <TextInput value={row.name} onChange={(name) => patch(row.id, { name })} />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label={xLabel}>
          <NumInput value={xy.x} step={0.01} onChange={(v) => patch(row.id, { x: v })} />
        </Field>
        <Field label={yLabel}>
          <NumInput value={xy.y} step={0.01} onChange={(v) => patch(row.id, { y: v })} />
        </Field>
        <Field label="Rotation (deg)">
          <NumInput value={row.rotation_deg} step={0.1} onChange={(v) => patch(row.id, { rotation_deg: v })} />
        </Field>
      </div>
      {row.type === "tracker" ? (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Type">
            <TextInput
              value={row.tracker_type || row.name}
              onChange={(tracker_type) => patch(row.id, { tracker_type, name: tracker_type })}
            />
          </Field>
          <Field label="Strings">
            <NumInput value={row.strings} min={1} onChange={(v) => patch(row.id, { strings: v })} />
          </Field>
          <Field label="Length (m)">
            <NumInput value={row.length_m} step={0.1} onChange={(v) => patch(row.id, { length_m: v })} />
          </Field>
          <Field label="Width (m)">
            <NumInput value={row.width_m} step={0.1} onChange={(v) => patch(row.id, { width_m: v })} />
          </Field>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-2">
          <Field label="Max inputs">
            <NumInput value={row.max_inputs} onChange={(v) => patch(row.id, { max_inputs: v })} />
          </Field>
          <Field label="Max current (A)">
            <NumInput value={row.max_current_a} step={0.1} onChange={(v) => patch(row.id, { max_current_a: v })} />
          </Field>
        </div>
      )}
      <Field label="Parent (CB / SB / ITS)">
        <select
          className="w-full text-[13px]"
          value={row.parent_id ?? ""}
          onChange={(e) => {
            const v = e.target.value;
            if (!v) patch(row.id, { clear_parent: true, parent_id: null });
            else patch(row.id, { parent_id: v });
          }}
        >
          <option value="">None</option>
          {parents
            .filter((p) => p.id !== row.id)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
        </select>
      </Field>
      {onOpenList ? (
        <Button variant="ghost" onClick={onOpenList}>
          Assets list
        </Button>
      ) : null}
    </div>
  );
}
