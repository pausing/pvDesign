import { useEffect, useId, useRef } from "react";
import { Button, Field } from "./ui";
import type { ItsDistributeRequest } from "../types/project";

export function ItsDistributeDialog({
  open,
  form,
  onChange,
  onClose,
  onRun,
  busy,
  error,
  selectedTrackers,
  selectedCbs,
}: {
  open: boolean;
  form: ItsDistributeRequest;
  onChange: (next: ItsDistributeRequest) => void;
  onClose: () => void;
  onRun: () => void;
  busy?: boolean;
  error?: string | null;
  selectedTrackers: number;
  selectedCbs: number;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  return (
    <dialog ref={ref} aria-labelledby={titleId} onClose={onClose}>
      <form
        className="space-y-3 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          onRun();
        }}
      >
        <h2 id={titleId} className="text-[15px] font-medium text-text">
          Distribute trackers
        </h2>
        <p className="text-[12px] text-muted">
          Keep every tracker together (all of its strings on one combiner). Capacity is never exceeded;
          leftovers are reported if boxes are full.
        </p>
        <Field label="Scope">
          <select
            className="w-full"
            value={form.scope}
            onChange={(e) => onChange({ ...form, scope: e.target.value as ItsDistributeRequest["scope"] })}
          >
            <option value="selected">Selected trackers ({selectedTrackers})</option>
            <option value="field">Table field of selection</option>
            <option value="block">Whole PV block</option>
          </select>
        </Field>
        <Field label="Target combiner boxes">
          <select
            className="w-full"
            value={form.target}
            onChange={(e) => onChange({ ...form, target: e.target.value as ItsDistributeRequest["target"] })}
          >
            <option value="all">All CBs in this block</option>
            <option value="selected">Selected CBs ({selectedCbs})</option>
          </select>
        </Field>
        <Field label="Mode">
          <select
            className="w-full"
            value={form.mode}
            onChange={(e) => onChange({ ...form, mode: e.target.value as ItsDistributeRequest["mode"] })}
          >
            <option value="nearest">Nearest (min cable)</option>
            <option value="balanced">Balanced (even strings, contiguous)</option>
          </select>
        </Field>
        <p className="text-[11px] text-muted">
          Nearest uses Manhattan metres to the tracker end closest to each CB (true coordinates when
          the plant is georeferenced) and prefers clustered row sweeps. Balanced spreads strings
          evenly while walking rows left-to-right.
        </p>
        {error ? <p className="text-[12px] text-danger">{error}</p> : null}
        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" disabled={busy}>
            Distribute
          </Button>
        </div>
      </form>
    </dialog>
  );
}
