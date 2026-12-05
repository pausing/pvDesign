import { useEffect, useId, useRef } from "react";
import { Button, Field, NumInput } from "./ui";
import { capacityOf, connectionLevels, instancesForLevel, isStringLevel } from "../lib/itsConnections";
import type { ItsOptimizePreview, ItsOptimizeSettings, ItsPlacedItem, ItsPvBlock } from "../types/project";

export function defaultOptimizeForm(block: ItsPvBlock): ItsOptimizeSettings {
  const saved = block.optimize_settings;
  const stack = connectionLevels(block);
  const parent = stack.find((l) => !isStringLevel(l));
  const boxes = parent
    ? (instancesForLevel(block, parent).filter((i): i is ItsPlacedItem => "kind" in i) as ItsPlacedItem[])
    : [];
  const specCap = boxes[0] ? capacityOf(block, boxes[0]).inputs : 16;
  const maxInputs = saved?.max_inputs ?? specCap ?? 16;
  return {
    max_inputs: maxInputs,
    string_cable_cost_per_m: saved?.string_cable_cost_per_m ?? 8,
    downstream_cable_cost_per_m: saved?.downstream_cable_cost_per_m ?? 12,
    box_cost: saved?.box_cost ?? 0,
    extra_boxes: saved?.extra_boxes ?? 0,
    box_count: saved?.box_count ?? null,
    optimize_downstream: saved?.optimize_downstream ?? false,
    seed: saved?.seed ?? 1,
    level_id: saved?.level_id ?? parent?.id ?? null,
  };
}

export function ItsOptimizeDialog({
  open,
  block,
  form,
  onChange,
  onClose,
  onRun,
  busy,
  error,
}: {
  open: boolean;
  block: ItsPvBlock;
  form: ItsOptimizeSettings;
  onChange: (next: ItsOptimizeSettings) => void;
  onClose: () => void;
  onRun: () => void;
  busy?: boolean;
  error?: string | null;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const stack = connectionLevels(block);
  const parent = stack.find((l) => !isStringLevel(l));
  const downstream = parent ? stack[stack.findIndex((l) => l.id === parent.id) + 1] : undefined;
  const maxInputs = form.max_inputs && form.max_inputs > 0 ? form.max_inputs : 16;
  const kMin = Math.max(1, Math.ceil(block.strings.length / maxInputs));

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
    >
      <form
        className="space-y-3 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          onRun();
        }}
      >
        <h2 id={titleId} className="text-[15px] font-medium text-text">
          Optimize box positions
        </h2>
        <p className="text-[12px] text-muted">
          Place {parent?.label ?? "combiner boxes"} to minimize Manhattan cable cost. Trackers stay put.
          Boxes snap to tracker ends, row gaps, or empty grid cells.
        </p>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Max strings per box">
            <NumInput
              min={1}
              value={form.max_inputs}
              onChange={(v) => onChange({ ...form, max_inputs: v })}
            />
          </Field>
          <Field label="Box count (blank = auto)">
            <NumInput
              min={1}
              placeholder={String(kMin)}
              value={form.box_count}
              onChange={(v) => onChange({ ...form, box_count: v })}
            />
          </Field>
          <Field label="String cable $/m">
            <NumInput
              min={0}
              step={0.1}
              value={form.string_cable_cost_per_m}
              onChange={(v) => onChange({ ...form, string_cable_cost_per_m: v ?? 0 })}
            />
          </Field>
          <Field label="Fixed cost per box">
            <NumInput min={0} step={1} value={form.box_cost} onChange={(v) => onChange({ ...form, box_cost: v ?? 0 })} />
          </Field>
          {downstream ? (
            <Field label={`${parent?.label ?? "CB"}→${downstream.label} cable $/m`}>
              <NumInput
                min={0}
                step={0.1}
                value={form.downstream_cable_cost_per_m}
                onChange={(v) => onChange({ ...form, downstream_cable_cost_per_m: v ?? 0 })}
              />
            </Field>
          ) : null}
          <Field label="Try extra box counts (k…k+N)">
            <NumInput
              min={0}
              max={8}
              value={form.extra_boxes}
              onChange={(v) => onChange({ ...form, extra_boxes: v ?? 0 })}
            />
          </Field>
        </div>
        {downstream ? (
          <label className="flex items-center gap-2 text-[12px] text-muted">
            <input
              type="checkbox"
              checked={form.optimize_downstream}
              onChange={(e) => onChange({ ...form, optimize_downstream: e.target.checked })}
            />
            Also optimize {downstream.label} positions given the new boxes
          </label>
        ) : null}
        <p className="text-[11px] text-muted">
          Default count k = ⌈{block.strings.length} strings / {maxInputs} inputs⌉ = {kMin}. Capacity (inputs and
          current) is a hard limit.
        </p>
        {error ? <p className="text-[12px] text-danger">{error}</p> : null}
        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "Running…" : "Run"}
          </Button>
        </div>
      </form>
    </dialog>
  );
}

export function OptimizePreviewBar({
  preview,
  onApply,
  onCancel,
  busy,
}: {
  preview: ItsOptimizePreview;
  onApply: () => void;
  onCancel: () => void;
  busy?: boolean;
}) {
  const b = preview.before;
  const a = preview.after;
  return (
    <div className="border-b border-line bg-raised px-4 py-2">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-[12px] text-text">
          Preview · cable {b.string_length_m.toFixed(1)} m → {a.string_length_m.toFixed(1)} m · cost $
          {b.total_cost.toFixed(0)} → ${a.total_cost.toFixed(0)} · boxes {b.box_count} → {a.box_count}
          {a.unassigned ? ` · ${a.unassigned} unassigned` : ""}
        </p>
        <div className="ml-auto flex gap-2">
          <Button type="button" variant="ghost" disabled={busy} onClick={onCancel}>
            Cancel
          </Button>
          <Button type="button" variant="primary" disabled={busy} onClick={onApply}>
            Apply
          </Button>
        </div>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted">
        {preview.fills.map((fill) => (
          <span key={fill.id}>
            {fill.name} {fill.used}/{fill.capacity}
          </span>
        ))}
      </div>
    </div>
  );
}
