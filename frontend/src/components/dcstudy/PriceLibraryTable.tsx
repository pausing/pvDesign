import { useEffect, useState } from "react";
import { api, downloadBlob } from "../../api/client";
import type { PriceLibrary } from "../../types/dcStudy";
import { Button } from "../ui";
import { useI18n } from "../../lib/i18n";

export function PriceLibraryTable({ libraryId, onChangeId }: { libraryId: string; onChangeId: (id: string) => void }) {
  const { t } = useI18n();
  const [libs, setLibs] = useState<{ id: string; name: string }[]>([]);
  const [lib, setLib] = useState<PriceLibrary | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    void api.listPriceLibraries().then(setLibs);
  }, []);

  useEffect(() => {
    if (!libraryId) return;
    void api.getPriceLibrary(libraryId).then(setLib);
  }, [libraryId]);

  const rows = (lib?.items ?? []).filter((i) => i.description.toLowerCase().includes(filter.toLowerCase()) || i.region.includes(filter.toUpperCase()));

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-[12px] text-muted">
          {t("biblioteca")}
          <select className="ml-2" value={libraryId} onChange={(e) => onChangeId(e.target.value)}>
            {libs.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </label>
        <input className="text-[12px]" placeholder="filtro" value={filter} onChange={(e) => setFilter(e.target.value)} />
        {lib ? (
          <>
            <Button
              variant="ghost"
              onClick={() => void api.exportPriceLibrary(lib.id).then((b) => downloadBlob(`${lib.name}.xlsx`, b))}
            >
              Export xlsx
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                const input = document.createElement("input");
                input.type = "file";
                input.accept = ".xlsx";
                input.onchange = () => {
                  const f = input.files?.[0];
                  if (!f) return;
                  void api.importPriceLibrary(lib.id, f).then(setLib);
                };
                input.click();
              }}
            >
              Import xlsx
            </Button>
          </>
        ) : null}
      </div>
      <div className="max-h-80 overflow-auto text-[11px]">
        <table className="w-full border-collapse">
          <thead>
            <tr className="text-left text-muted">
              <th>key</th>
              <th>región</th>
              <th>descripción</th>
              <th>mat</th>
              <th>MO</th>
              <th>est.</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 200).map((row, i) => (
              <tr key={`${row.key}-${row.region}-${i}`} className="border-t border-line">
                <td>{row.key}</td>
                <td>{row.region}</td>
                <td>{row.description}</td>
                <td>{row.material_per_unit}</td>
                <td>{row.labor_per_unit}</td>
                <td>{row.estimated ? <span className="rounded bg-amber/20 px-1 text-amber">{t("estimado")}</span> : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
