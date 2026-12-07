import { useState } from "react";
import { ItsPlantCanvas } from "./ItsPlantCanvas";
import { Button } from "./ui";
import type { ItsPvBlock, PlantCrs } from "../types/project";

/** Read-only / Estudio DC preview of the shared ITS canvas. Grouping uses ItsPlantCanvas directly. */
export function ItsConnectionCanvas({
  block,
  onChange,
  onAutoAssign,
  onOptimize,
  onImportDxf,
  onDistribute,
  crs,
  busy,
  readOnly,
  focusId,
  onSelectionChange,
}: {
  block: ItsPvBlock;
  onChange: (next: ItsPvBlock) => void;
  onAutoAssign: (levelId: string | null) => void;
  onOptimize?: () => void;
  onImportDxf?: () => void;
  onDistribute?: (sel: { trackers: string[]; cbs: string[] }) => void;
  crs?: PlantCrs | null;
  busy?: boolean;
  readOnly?: boolean;
  focusId?: string | null;
  onSelectionChange?: (ids: string[]) => void;
}) {
  const [selection, setSelection] = useState<string[]>([]);
  return (
    <ItsPlantCanvas
      mode={readOnly ? "preview" : "grouping"}
      block={block}
      onViewChange={onChange}
      crs={crs}
      busy={busy}
      readOnly={readOnly}
      focusId={focusId}
      selection={selection}
      onSelectionChange={(ids) => {
        setSelection(ids);
        onSelectionChange?.(ids);
      }}
      extraToolbar={
        readOnly ? null : (
          <>
            <Button variant="primary" disabled={busy} onClick={() => onAutoAssign(null)}>
              Auto-assign nearest
            </Button>
            {onDistribute ? (
              <Button disabled={busy} onClick={() => onDistribute({ trackers: [], cbs: [] })}>
                Distribute
              </Button>
            ) : null}
            {onOptimize ? (
              <Button disabled={busy} onClick={onOptimize}>
                Optimize
              </Button>
            ) : null}
            {onImportDxf ? (
              <Button disabled={busy} onClick={onImportDxf}>
                Import DXF
              </Button>
            ) : null}
          </>
        )
      }
    />
  );
}
