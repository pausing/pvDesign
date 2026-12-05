import type { ItsValidation } from "../types/project";
import { Card } from "./ui";

export function ItsValidationPanel({ validation }: { validation: ItsValidation }) {
  const fails = validation.warnings.filter((w) => w.level === "fail");
  const warns = validation.warnings.filter((w) => w.level === "warn");
  const infos = validation.warnings.filter((w) => w.level === "info");
  return (
    <Card className="p-3">
      <div className="text-[11px] uppercase tracking-wide text-muted">Validation</div>
      <p className="mt-1 text-[12px] text-muted">
        {validation.assigned_strings}/{validation.string_count} strings assigned · {validation.orphan_strings}{" "}
        orphans · {validation.overloaded_boxes} over-capacity
        {validation.cycles ? ` · ${validation.cycles} cycle(s)` : ""}
        {validation.missing_levels ? ` · ${validation.missing_levels} empty level(s)` : ""}
      </p>
      {validation.levels?.length ? (
        <ul className="mt-2 space-y-1 text-[12px]">
          {validation.levels.map((level) => (
            <li key={level.level_id} className="flex justify-between gap-2">
              <span>{level.label}</span>
              <span className={level.orphans || level.overloaded ? "text-warn" : "text-muted"}>
                {level.instance_count} · {level.assigned} linked
                {level.orphans ? ` · ${level.orphans} orphan` : ""}
                {level.overloaded ? ` · ${level.overloaded} overload` : ""}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="mt-2 max-h-40 space-y-1 overflow-auto">
        {fails.length + warns.length + infos.length === 0 ? (
          <p className="text-[12px] text-accent">Connections look complete.</p>
        ) : (
          validation.warnings.map((w, i) => (
            <p
              key={`${w.code}-${i}`}
              className={`text-[11px] ${
                w.level === "fail" ? "text-danger" : w.level === "warn" ? "text-warn" : "text-muted"
              }`}
            >
              {w.message}
            </p>
          ))
        )}
      </div>
    </Card>
  );
}
