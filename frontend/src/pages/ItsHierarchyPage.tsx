import { useNavigate, useOutletContext, useParams } from "react-router-dom";
import { ItsElectricalLevels } from "../components/ItsElectricalLevels";
import { ItsHierarchyTree } from "../components/ItsHierarchyTree";
import { Button } from "../components/ui";
import { api } from "../api/client";
import { DEFAULT_HIERARCHY, itsDesignOf, replaceItsBlock } from "../lib/itsDesign";
import type { ItsElectricalLevel } from "../types/project";
import type { ItsOutletContext } from "./ItsWorkspace";

export function ItsHierarchyPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { block, updateBlock, update } = useOutletContext<ItsOutletContext>();

  const persistLevels = (electrical_levels: ItsElectricalLevel[]) => {
    updateBlock((current) => ({
      ...current,
      hierarchy: { ...(current.hierarchy ?? DEFAULT_HIERARCHY), electrical_levels },
    }));
    if (!id) return;
    void api.putItsElectricalLevels(id, block.id, electrical_levels).then((result) => {
      update((p) => ({ ...p, its_design: replaceItsBlock(itsDesignOf(p), result.block) }));
    });
  };

  return (
    <div className="mx-auto h-full min-h-0 max-w-3xl overflow-auto px-6 py-6">
      <h2 className="text-[15px] font-medium">Hierarchy</h2>
      <p className="mt-1 text-[13px] text-muted">
        Configure the electrical levels of this plant, then set counts on Quantities and wire them
        on Grouping. Asset-type nesting below is conceptual only.
      </p>
      <div className="mt-4">
        <ItsElectricalLevels
          block={block}
          onChange={persistLevels}
          onAdd={(label) => {
            if (!id) return;
            void api.addItsElectricalLevel(id, block.id, label).then((result) => {
              update((p) => ({ ...p, its_design: replaceItsBlock(itsDesignOf(p), result.block) }));
            });
          }}
        />
      </div>
      <details className="mt-6">
        <summary className="cursor-pointer text-[13px] text-muted">Asset type nesting</summary>
        <div className="mt-3">
          <ItsHierarchyTree block={block} onMove={(next) => updateBlock(() => next)} />
        </div>
      </details>
      <div className="mt-5 flex flex-wrap gap-2">
        <Button variant="primary" onClick={() => id && navigate(`/its/${id}/quantities`)}>
          Set quantities
        </Button>
        <Button onClick={() => id && navigate(`/its/${id}/grouping`)}>Go to connections</Button>
      </div>
    </div>
  );
}
