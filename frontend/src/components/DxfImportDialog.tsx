import { useEffect, useId, useRef, useState } from "react";
import { api } from "../api/client";
import type { DxfInspect, DxfLayerMapping, DxfPreview, Project } from "../types/project";
import { Button, Field, NumInput, TextInput } from "./ui";

const GUIDE = `DXF convention (projected metres, typically UTM):

• One entity per tracker. Preferred: block INSERT — insertion point = tracker centre, AutoCAD rotation = tracker axis (0 = east, CCW). The app converts to 0 = north-south, clockwise from north. Nested inserts and non-1 scales use the block footprint. Axes more than 5° from N-S are warned.
• Also accepted: closed rectangular LWPOLYLINE/POLYLINE (long side = axis, centre = centroid).
• Trackers on a dedicated layer (default PV_TRACKERS). Other layers are ignored unless mapped below.
• Strings: block attribute STRINGS (optional TRACKER_ID), else the per-type table (names like TRK_2x28 → 2 strings).
• PV block boundaries: closed polylines on PV_BLOCKS with TEXT/MTEXT (or attribute) for the block ID. Trackers are assigned by point-in-polygon. Optionally import into the current PV block only.
• Optional boxes: blocks on PV_CB and PV_ITS become combiner boxes / ITS at those positions.
• Units: metres in a projected CRS. Enter the EPSG code (stored on the plant). Z is ignored. If $INSUNITS is millimetres, values are converted to metres.
• Do not upload exploded module geometry, hatches, unbound xrefs, or DWG — save a DXF from CAD.`;

export function DxfImportDialog({
  open,
  projectId,
  blockId,
  onClose,
  onApplied,
}: {
  open: boolean;
  projectId: string;
  blockId?: string | null;
  onClose: () => void;
  onApplied: (project: Project) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const titleId = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inspect, setInspect] = useState<DxfInspect | null>(null);
  const [preview, setPreview] = useState<DxfPreview | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);
  const [epsg, setEpsg] = useState(32630);
  const [mapping, setMapping] = useState<DxfLayerMapping>({
    tracker_layer: "PV_TRACKERS",
    block_layer: "PV_BLOCKS",
    cb_layer: "PV_CB",
    its_layer: "PV_ITS",
  });
  const [stringsByType, setStringsByType] = useState<Record<string, number>>({});
  const [defaultStrings, setDefaultStrings] = useState(2);
  const [defaultLength, setDefaultLength] = useState(64);
  const [defaultWidth, setDefaultWidth] = useState(2.4);
  const [currentOnly, setCurrentOnly] = useState(true);
  const [importBoxes, setImportBoxes] = useState(true);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  useEffect(() => {
    if (!open) {
      setInspect(null);
      setPreview(null);
      setError(null);
      setBusy(false);
    }
  }, [open]);

  const payload = () => ({
    token: inspect?.token ?? "",
    epsg,
    mapping,
    strings_by_type: stringsByType,
    default_strings: defaultStrings,
    default_length_m: defaultLength,
    default_width_m: defaultWidth,
    current_block_only: currentOnly,
    import_boxes: importBoxes,
    block_id: blockId ?? null,
  });

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      if (file.name.toLowerCase().endsWith(".dwg")) {
        throw new Error("DWG is not supported. Save a copy as DXF in your CAD software.");
      }
      const info = await api.inspectDxf(projectId, file);
      setInspect(info);
      setMapping(info.suggested_mapping);
      setStringsByType(info.strings_by_type ?? {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not read DXF");
    } finally {
      setBusy(false);
    }
  };

  const pickFile = () => fileRef.current?.click();

  const runPreview = async () => {
    if (!inspect) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.previewDxf(projectId, payload());
      setPreview(result.preview);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    } finally {
      setBusy(false);
    }
  };

  const runApply = async () => {
    if (!inspect) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.applyDxf(projectId, payload());
      onApplied(result.project);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog ref={ref} aria-labelledby={titleId} onClose={onClose} className="w-[min(44rem,92vw)] max-w-none">
      <div className="max-h-[85vh] space-y-3 overflow-auto p-4">
        <h2 id={titleId} className="text-[15px] font-medium text-text">
          Import DXF tracker layout
        </h2>
        <p className="text-[12px] text-muted">
          Place trackers georeferenced at true scale so cable lengths and the box optimizer use real metres.
        </p>
        <button type="button" className="text-[12px] text-accent" onClick={() => setGuideOpen((v) => !v)}>
          {guideOpen ? "Hide" : "Show"} DXF import guide
        </button>
        {guideOpen ? (
          <pre className="whitespace-pre-wrap rounded-md border border-line bg-raised p-3 text-[11px] text-muted">{GUIDE}</pre>
        ) : null}

        <input
          ref={fileRef}
          type="file"
          accept=".dxf,image/vnd.dxf,application/dxf"
          className="hidden"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" disabled={busy} onClick={() => pickFile()}>
            Choose DXF
          </Button>
          {inspect ? <span className="self-center text-[12px] text-muted">{inspect.filename}</span> : null}
        </div>

        {inspect ? (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Field label="EPSG">
                <NumInput value={epsg} onChange={(v) => setEpsg(Math.round(v ?? 32630))} />
              </Field>
              <Field label="Tracker layer">
                <select
                  className="w-full text-[13px]"
                  value={mapping.tracker_layer}
                  onChange={(e) => setMapping({ ...mapping, tracker_layer: e.target.value })}
                >
                  {inspect.layers.map((layer) => (
                    <option key={layer.name} value={layer.name}>
                      {layer.name} ({layer.count})
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="PV blocks layer">
                <TextInput value={mapping.block_layer} onChange={(v) => setMapping({ ...mapping, block_layer: v })} />
              </Field>
              <Field label="Combiner layer">
                <TextInput value={mapping.cb_layer} onChange={(v) => setMapping({ ...mapping, cb_layer: v })} />
              </Field>
              <Field label="ITS layer">
                <TextInput value={mapping.its_layer} onChange={(v) => setMapping({ ...mapping, its_layer: v })} />
              </Field>
              <Field label="Default strings / tracker">
                <NumInput value={defaultStrings} min={1} onChange={(v) => setDefaultStrings(Math.max(1, v ?? 2))} />
              </Field>
              <Field label="Fallback L × W (m)">
                <div className="flex gap-1">
                  <NumInput value={defaultLength} onChange={(v) => setDefaultLength(v ?? 64)} />
                  <NumInput value={defaultWidth} onChange={(v) => setDefaultWidth(v ?? 2.4)} />
                </div>
              </Field>
            </div>
            <label className="flex items-center gap-2 text-[12px] text-muted">
              <input type="checkbox" checked={currentOnly} onChange={(e) => setCurrentOnly(e.target.checked)} />
              Import into the current PV block only
            </label>
            <label className="flex items-center gap-2 text-[12px] text-muted">
              <input type="checkbox" checked={importBoxes} onChange={(e) => setImportBoxes(e.target.checked)} />
              Import combiner boxes / ITS from PV_CB and PV_ITS
            </label>
            {Object.keys(stringsByType).length ? (
              <div>
                <p className="mb-1 text-[12px] text-muted">Strings per block type</p>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {Object.entries(stringsByType).map(([name, n]) => (
                    <Field key={name} label={name}>
                      <NumInput
                        value={n}
                        min={1}
                        onChange={(v) => setStringsByType({ ...stringsByType, [name]: Math.max(1, v ?? 1) })}
                      />
                    </Field>
                  ))}
                </div>
              </div>
            ) : null}
            {inspect.warnings.length ? (
              <div className="space-y-1 text-[12px] text-danger">
                {inspect.warnings.map((w) => (
                  <p key={w}>{w}</p>
                ))}
              </div>
            ) : null}
            <p className="text-[12px] text-muted">
              {inspect.tracker_candidates} tracker-layer entities · {inspect.block_names.length} block names
              {inspect.insunits === 4 ? " · $INSUNITS mm → metres" : inspect.insunits === 6 ? " · metres" : " · check units"}
            </p>
            <div className="flex gap-2">
              <Button disabled={busy} onClick={() => void runPreview()}>
                Preview
              </Button>
              <Button variant="primary" disabled={busy || !preview} onClick={() => void runApply()}>
                Apply to plant
              </Button>
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
            </div>
          </>
        ) : (
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        )}

        {preview ? (
          <div className="rounded-md border border-line bg-raised p-3 text-[12px]">
            <p>
              {preview.tracker_count} trackers · {preview.strings_total} strings · {preview.pv_block_count} PV
              block outlines · {preview.cb_count} CB · {preview.its_count} ITS
            </p>
            <ul className="mt-2 space-y-0.5">
              {preview.by_type.map((row) => (
                <li key={row.type}>
                  {row.type}: {row.count} trackers, {row.strings} strings
                </li>
              ))}
            </ul>
            {preview.by_pv_block.length ? (
              <ul className="mt-2 space-y-0.5 text-muted">
                {preview.by_pv_block.map((row) => (
                  <li key={row.name}>
                    {row.name}: {row.trackers} trackers, {row.strings} strings
                  </li>
                ))}
              </ul>
            ) : null}
            {preview.warnings.map((w) => (
              <p key={w} className="mt-1 text-danger">
                {w}
              </p>
            ))}
          </div>
        ) : null}
        {error ? <p className="text-[12px] text-danger">{error}</p> : null}
      </div>
    </dialog>
  );
}
