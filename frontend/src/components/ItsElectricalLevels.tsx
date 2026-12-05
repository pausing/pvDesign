import { Button, Card, TextInput } from "./ui";
import { ensureElectricalLevels, isStringLevel } from "../lib/itsConnections";
import type { ItsElectricalLevel, ItsPvBlock } from "../types/project";

export function ItsElectricalLevels({
  block,
  onChange,
  onAdd,
}: {
  block: ItsPvBlock;
  onChange: (levels: ItsElectricalLevel[]) => void;
  onAdd: (label: string) => void;
}) {
  const levels = [...ensureElectricalLevels(block)].sort((a, b) => a.order - b.order);

  const move = (index: number, dir: -1 | 1) => {
    const next = [...levels];
    const target = index + dir;
    if (target < 0 || target >= next.length) return;
    const tmp = next[index];
    next[index] = next[target];
    next[target] = tmp;
    onChange(next.map((level, order) => ({ ...level, order })));
  };

  return (
    <div className="space-y-3">
      <p className="text-[13px] text-muted">
        Electrical stack for this plant. Lowest level (strings) feeds the next enabled parent. Skip a
        level to jump over it. Rename and reorder freely; custom levels get node instances from
        Quantities.
      </p>
      <div className="space-y-2">
        {levels.map((level, index) => (
          <Card key={level.id} className={`flex items-center gap-2 p-2 ${level.enabled ? "" : "opacity-60"}`}>
            <div className="flex flex-col">
              <button type="button" className="px-1 text-[11px] text-muted" onClick={() => move(index, -1)} disabled={index === 0}>
                ↑
              </button>
              <button
                type="button"
                className="px-1 text-[11px] text-muted"
                onClick={() => move(index, 1)}
                disabled={index === levels.length - 1}
              >
                ↓
              </button>
            </div>
            <div className="min-w-0 flex-1">
              <TextInput
                value={level.label}
                onChange={(label) =>
                  onChange(levels.map((item) => (item.id === level.id ? { ...item, label } : item)))
                }
              />
              <div className="mt-0.5 text-[11px] text-muted">
                {level.key}
                {isStringLevel(level) ? " · from tables" : ` · ${level.count} instances`}
              </div>
            </div>
            <label className="flex items-center gap-1 text-[12px] text-muted">
              <input
                type="checkbox"
                checked={level.enabled}
                disabled={isStringLevel(level)}
                onChange={(e) =>
                  onChange(levels.map((item) => (item.id === level.id ? { ...item, enabled: e.target.checked } : item)))
                }
              />
              On
            </label>
          </Card>
        ))}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          onClick={() => {
            const label = window.prompt("New electrical level name", "Custom box");
            if (label?.trim()) onAdd(label.trim());
          }}
        >
          Add level
        </Button>
      </div>
      <p className="text-[11px] text-muted">
        Default stack is String → Combiner box (CB) → Sectioning box (SB) → Inverter/transformer skid.
      </p>
    </div>
  );
}
