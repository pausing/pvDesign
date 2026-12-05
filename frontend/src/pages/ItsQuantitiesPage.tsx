import { useMemo, useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { Button, Card, Field, NumInput } from "../components/ui";
import { applyHierarchy, firstSpec, inferHierarchy, itemsOf } from "../lib/itsDesign";
import { ensureElectricalLevels, isStringLevel } from "../lib/itsConnections";
import type { ItsHierarchy } from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

export function ItsQuantitiesPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { block, updateBlock } = useOutletContext<ItsOutletContext>();
  const inferred = useMemo(() => inferHierarchy(block), [block]);
  const [qty, setQty] = useState(() => ({
    modules_per_string: inferred.modules_per_string,
    strings_per_table: inferred.strings_per_table,
    table_count: inferred.table_count,
    string_box_count: inferred.string_box_count,
    sectioning_box_count: inferred.sectioning_box_count ?? 0,
    its_count: inferred.its_count,
  }));
  const [autoAssign, setAutoAssign] = useState(inferred.auto_assign);
  const [levelCounts, setLevelCounts] = useState(() =>
    Object.fromEntries(ensureElectricalLevels(block).map((l) => [l.id, l.count])),
  );

  const electrical = ensureElectricalLevels(block).map((level) => ({
    ...level,
    count: levelCounts[level.id] ?? level.count,
  }));

  const draft: ItsHierarchy = {
    ...qty,
    auto_assign: autoAssign,
    levels: inferred.levels,
    electrical_levels: electrical.map((level) => {
      if (level.key === "combiner_box") return { ...level, count: qty.string_box_count };
      if (level.key === "sectioning_box") return { ...level, count: qty.sectioning_box_count };
      if (level.key === "skid") return { ...level, count: qty.its_count };
      return level;
    }),
  };

  const module = firstSpec(block, "module");
  const stringCount = Math.max(0, draft.table_count) * Math.max(1, draft.strings_per_table);
  const moduleCount = stringCount * Math.max(1, draft.modules_per_string);
  const dcKwp = module?.pmp_w ? (moduleCount * module.pmp_w) / 1000 : null;
  const liveTables = itemsOf(block, "table").reduce((n, t) => n + t.rows * t.tables_per_row, 0);
  const liveBoxes = itemsOf(block, "string_box").length;
  const liveSb = itemsOf(block, "sectioning_box").length;
  const liveIts = itemsOf(block, "its").length;
  const liveStrings = block.strings.length;

  const patchQty = (partial: Partial<typeof qty>) => setQty((prev) => ({ ...prev, ...partial }));

  const apply = () => {
    const next: ItsHierarchy = {
      modules_per_string: Math.max(1, draft.modules_per_string),
      strings_per_table: Math.max(1, draft.strings_per_table),
      table_count: Math.max(0, draft.table_count),
      string_box_count: Math.max(0, draft.string_box_count),
      sectioning_box_count: Math.max(0, draft.sectioning_box_count ?? 0),
      its_count: Math.max(0, draft.its_count),
      auto_assign: draft.auto_assign,
      levels: draft.levels,
      electrical_levels: draft.electrical_levels,
    };
    if (!next.auto_assign) {
      const ok = window.confirm(
        "Apply will resize instances from these counts. Existing parent mappings are kept for IDs that still exist. Continue?",
      );
      if (!ok) return;
    }
    updateBlock((current) => applyHierarchy(current, next));
  };

  const missingSpecs = ["module", "string", "string_box", "its", "tracker"].filter(
    (kind) => !block.catalog.some((s) => s.kind === kind),
  );

  return (
    <div className="mx-auto grid h-full min-h-0 max-w-5xl grid-cols-1 gap-6 overflow-auto px-6 py-6 lg:grid-cols-[1fr_280px]">
      <section>
        <h2 className="text-[15px] font-medium">Quantities</h2>
        <p className="mt-1 text-[13px] text-muted">
          How many of each electrical level this PV block has. Apply creates table geometry and
          instances per enabled level. Connections are edited on Grouping.
        </p>
        {missingSpecs.length ? (
          <p className="mt-3 text-[12px] text-warn">
            Missing specs: {missingSpecs.join(", ")}. Add them on Assets first.
          </p>
        ) : null}
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Modules per string">
            <NumInput
              min={1}
              value={draft.modules_per_string}
              onChange={(v) => patchQty({ modules_per_string: v ?? 1 })}
            />
          </Field>
          <Field label="Strings per table">
            <NumInput
              min={1}
              value={draft.strings_per_table}
              onChange={(v) => patchQty({ strings_per_table: v ?? 1 })}
            />
          </Field>
          <Field label="Number of tables">
            <NumInput min={0} value={draft.table_count} onChange={(v) => patchQty({ table_count: v ?? 0 })} />
          </Field>
          {electrical
            .filter((level) => level.enabled && !isStringLevel(level))
            .map((level) => {
              const isCb = level.key === "combiner_box";
              const isSb = level.key === "sectioning_box";
              const isSkid = level.key === "skid";
              const value = isCb
                ? draft.string_box_count
                : isSb
                  ? draft.sectioning_box_count
                  : isSkid
                    ? draft.its_count
                    : (levelCounts[level.id] ?? level.count);
              return (
                <Field key={level.id} label={`Number of ${level.label}`}>
                  <NumInput
                    min={0}
                    value={value}
                    onChange={(v) => {
                      const n = v ?? 0;
                      if (isCb) patchQty({ string_box_count: n });
                      else if (isSb) patchQty({ sectioning_box_count: n });
                      else if (isSkid) patchQty({ its_count: n });
                      setLevelCounts((prev) => ({ ...prev, [level.id]: n }));
                    }}
                  />
                </Field>
              );
            })}
          <label className="flex items-end gap-2 pb-2 text-[13px] text-muted">
            <input type="checkbox" checked={autoAssign} onChange={(e) => setAutoAssign(e.target.checked)} />
            Round-robin assign along the electrical stack
          </label>
        </div>
        <Card className="mt-4 p-4 text-[13px]">
          <div className="text-[12px] uppercase tracking-wide text-muted">From these counts</div>
          <p className="mt-2 text-muted">
            {draft.its_count} skids · {draft.sectioning_box_count} SB · {draft.string_box_count} CB ·{" "}
            {stringCount} strings · {draft.table_count} tables · {moduleCount} modules
            {dcKwp != null ? ` · ${dcKwp.toFixed(1)} kWp` : ""}
          </p>
        </Card>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="primary" onClick={apply} disabled={missingSpecs.length > 0 && !block.catalog.length}>
            Apply quantities
          </Button>
          <Button onClick={() => id && navigate(`/its/${id}/hierarchy`)}>Back to hierarchy</Button>
          <Button onClick={() => id && navigate(`/its/${id}/grouping`)}>Go to connections</Button>
        </div>
        <p className="mt-3 text-[12px] text-muted">
          Live instances: {liveTables} tables · {liveStrings} strings · {liveBoxes} CB · {liveSb} SB ·{" "}
          {liveIts} ITS
        </p>
      </section>
      <aside>
        <div className="text-[12px] uppercase tracking-wide text-muted">Electrical levels</div>
        <p className="mb-2 mt-1 text-[12px] text-muted">From Hierarchy — skip/rename there.</p>
        <Card className="p-3">
          {electrical.map((level) => (
            <div key={level.id} className={`py-1 text-[13px] ${level.enabled ? "" : "text-muted line-through"}`}>
              {level.label}
            </div>
          ))}
        </Card>
      </aside>
    </div>
  );
}
