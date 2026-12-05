import { useMemo, useState, type ClipboardEvent } from "react";
import { Button, NumInput } from "./ui";
import {
  capacityOf,
  connectionLevels,
  connectionTableRows,
  instancesForLevel,
  isStringLevel,
  parentOfMap,
  patchItemCapacity,
  setParentOf,
} from "../lib/itsConnections";
import type { ItsPlacedItem, ItsPvBlock } from "../types/project";

export function ItsConnectionGrid({
  block,
  onChange,
}: {
  block: ItsPvBlock;
  onChange: (next: ItsPvBlock) => void;
}) {
  const higher = useMemo(() => connectionLevels(block).filter((l) => !isStringLevel(l)), [block]);
  const rows = useMemo(() => connectionTableRows(block), [block]);
  const [fillLevel, setFillLevel] = useState<string | null>(null);
  const [fillValue, setFillValue] = useState("");

  const optionsFor = (levelId: string) => {
    const level = higher.find((l) => l.id === levelId);
    if (!level) return [];
    return instancesForLevel(block, level) as ItsPlacedItem[];
  };

  const setParent = (childId: string, parentId: string | null) => {
    const parentOf = { ...parentOfMap(block) };
    if (parentId) parentOf[childId] = parentId;
    else delete parentOf[childId];
    onChange(setParentOf(block, parentOf));
  };

  const applyChain = (stringId: string, levelId: string, parentId: string | null) => {
    if (!parentId) {
      const row = rows.find((r) => r.string.id === stringId);
      const current = row?.parents[levelId];
      if (current) setParent(stringId, null);
      return;
    }
    const idx = higher.findIndex((l) => l.id === levelId);
    let childId = stringId;
    if (idx <= 0) {
      setParent(stringId, parentId);
      return;
    }
    const prevLevel = higher[idx - 1];
    const row = rows.find((r) => r.string.id === stringId);
    const prevParent = row?.parents[prevLevel.id];
    if (prevParent) setParent(prevParent, parentId);
    else setParent(childId, parentId);
    void childId;
  };

  const onPaste = (event: ClipboardEvent<HTMLTableElement>) => {
    const text = event.clipboardData.getData("text/plain");
    if (!text.includes("\t") && !text.includes("\n")) return;
    event.preventDefault();
    const lines = text.trim().split(/\r?\n/).map((line) => line.split("\t"));
    const parentOf = { ...parentOfMap(block) };
    lines.forEach((cols, i) => {
      const row = rows[i];
      if (!row) return;
      let child = row.string.id;
      higher.forEach((level, col) => {
        const token = (cols[col + 1] ?? cols[col] ?? "").trim();
        if (!token) return;
        const opts = optionsFor(level.id);
        const match = opts.find((o) => o.id === token || o.name.toLowerCase() === token.toLowerCase());
        if (match) {
          parentOf[child] = match.id;
          child = match.id;
        }
      });
    });
    onChange(setParentOf(block, parentOf));
  };

  const bulkFill = () => {
    if (!fillLevel || !fillValue) return;
    const opts = optionsFor(fillLevel);
    const match = opts.find((o) => o.id === fillValue || o.name.toLowerCase() === fillValue.toLowerCase());
    if (!match) return;
    const parentOf = { ...parentOfMap(block) };
    const idx = higher.findIndex((l) => l.id === fillLevel);
    for (const row of rows) {
      if (idx <= 0) parentOf[row.string.id] = match.id;
      else {
        const prev = row.parents[higher[idx - 1].id];
        if (prev) parentOf[prev] = match.id;
      }
    }
    onChange(setParentOf(block, parentOf));
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex flex-wrap items-end gap-2 border-b border-line px-3 py-2">
        <label className="text-[12px] text-muted">
          Bulk fill
          <select className="ml-2 text-[13px]" value={fillLevel ?? ""} onChange={(e) => setFillLevel(e.target.value || null)}>
            <option value="">Level…</option>
            {higher.map((level) => (
              <option key={level.id} value={level.id}>
                {level.label}
              </option>
            ))}
          </select>
        </label>
        <input
          className="w-40 text-[13px]"
          placeholder="Parent name or id"
          value={fillValue}
          onChange={(e) => setFillValue(e.target.value)}
        />
        <Button onClick={bulkFill} disabled={!fillLevel || !fillValue}>
          Fill column
        </Button>
        <span className="text-[11px] text-muted">Paste from Excel (tab-separated). Cable length is Manhattan, metres.</span>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-[12px]" onPaste={onPaste}>
          <thead className="sticky top-0 bg-panel">
            <tr>
              <th className="border-b border-line px-2 py-1 text-left font-medium">String ID</th>
              {higher.map((level) => (
                <th key={level.id} className="border-b border-line px-2 py-1 text-left font-medium">
                  {level.label}
                </th>
              ))}
              <th className="border-b border-line px-2 py-1 text-left font-medium">Length (m)</th>
              {higher.map((level) => (
                <th key={`${level.id}-cap`} className="border-b border-line px-2 py-1 text-left font-medium">
                  {level.label} cap
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.string.id} className="odd:bg-raised/40">
                <td className="border-b border-line px-2 py-1 font-mono text-[11px]">{row.string.id}</td>
                {higher.map((level, idx) => (
                  <td key={level.id} className="border-b border-line px-1 py-0.5">
                    <select
                      className="w-full text-[12px]"
                      value={row.parents[level.id] ?? ""}
                      onChange={(e) => {
                        const value = e.target.value || null;
                        if (idx === 0) setParent(row.string.id, value);
                        else {
                          const prev = row.parents[higher[idx - 1].id];
                          if (prev) setParent(prev, value);
                          else applyChain(row.string.id, level.id, value);
                        }
                      }}
                    >
                      <option value="">—</option>
                      {optionsFor(level.id).map((opt) => (
                        <option key={opt.id} value={opt.id}>
                          {opt.name}
                        </option>
                      ))}
                    </select>
                  </td>
                ))}
                <td className="border-b border-line px-2 py-1 text-muted">
                  {row.string.cable_length_m != null ? row.string.cable_length_m.toFixed(1) : "—"}
                </td>
                {higher.map((level) => {
                  const pid = row.parents[level.id];
                  const item = block.items.find((i) => i.id === pid);
                  if (!item) return <td key={`${level.id}-c`} className="border-b border-line px-1" />;
                  const cap = capacityOf(block, item);
                  return (
                    <td key={`${level.id}-c`} className="border-b border-line px-1 py-0.5">
                      <div className="flex gap-1">
                        <NumInput
                          className="w-16"
                          value={item.max_inputs ?? cap.inputs}
                          min={0}
                          onChange={(v) => onChange(patchItemCapacity(block, item.id, { max_inputs: v }))}
                        />
                        <NumInput
                          className="w-16"
                          value={item.max_current_a ?? cap.current}
                          min={0}
                          onChange={(v) => onChange(patchItemCapacity(block, item.id, { max_current_a: v }))}
                        />
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 ? <p className="px-3 py-4 text-[12px] text-muted">No strings. Apply quantities first.</p> : null}
      </div>
    </div>
  );
}
