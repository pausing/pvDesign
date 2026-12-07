import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  MIN_EQUIPMENT_HIT_PX,
  equipmentHitSize,
  equipmentPointerAction,
  pointHitsEquipment,
  wantsSelectChildren,
} from "../src/lib/itsPointer.ts";
import { translateAssetsCanvas } from "../src/lib/itsPlacement.ts";
import type { ItsPvBlock } from "../src/types/project.ts";

function sampleBlock(): ItsPvBlock {
  return {
    id: "b1",
    name: "block",
    notes: "",
    catalog: [],
    items: [
      {
        id: "cb-1",
        name: "CB 1",
        kind: "string_box",
        spec_id: null,
        x: 420,
        y: 80,
        rows: 1,
        tables_per_row: 1,
      },
    ],
    strings: [{ id: "s1", name: "S1", table_id: "tbl-a", spec_id: null }],
    assignments: { parent_of: { s1: "cb-1" }, string_to_box: {}, box_to_its: {} },
    view: { x: 0, y: 0, zoom: 1 },
  };
}

describe("placement box pointer", () => {
  it("single-click on a CB starts a drag, not select-children", () => {
    assert.equal(equipmentPointerAction("placement", { detail: 1 }), "drag");
    assert.equal(wantsSelectChildren({ detail: 1 }), false);
  });

  it("Alt-click or double-click selects children", () => {
    assert.equal(equipmentPointerAction("placement", { alt: true }), "select-children");
    assert.equal(equipmentPointerAction("placement", { detail: 2 }), "select-children");
    assert.equal(equipmentPointerAction("grouping", { alt: true }), "select-children");
  });

  it("dragging a CB moves the box itself", () => {
    const block = sampleBlock();
    const next = translateAssetsCanvas(block, ["cb-1"], 12, -4);
    const box = next.items.find((i) => i.id === "cb-1");
    assert.equal(box?.x, 432);
    assert.equal(box?.y, 76);
    assert.equal(next.tracker_poses && Object.keys(next.tracker_poses).length, 0);
  });

  it("keeps a minimum pixel hit radius at any zoom", () => {
    const block = sampleBlock();
    const box = block.items[0];
    const zoomedOut = equipmentHitSize("string_box", 0.25, block);
    assert.ok(zoomedOut.w * 0.25 >= MIN_EQUIPMENT_HIT_PX * 2 - 1e-6);
    const { x, y } = { x: box.x + 28, y: box.y + 18 };
    assert.equal(pointHitsEquipment(x + 10, y, box, block, 1), true);
    assert.equal(pointHitsEquipment(x + 80, y, box, block, 1), false);
    assert.equal(pointHitsEquipment(x + 10, y, box, block, 0.25), true);
  });
});
