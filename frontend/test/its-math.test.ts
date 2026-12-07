import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { gridToWorld, nudgeDelta, snapPoint, snapToGrid, snapToAssets, worldToGrid } from "../src/lib/itsSnap.ts";

const base = {
  magnet: true,
  show_grid: true,
  step_x: 1,
  step_y: 0.5,
  origin_x: 0,
  origin_y: 0,
  rotation_deg: 0,
  snap_to_asset: false,
};

describe("snap math", () => {
  it("snaps to independent X/Y steps", () => {
    const p = snapToGrid(1.4, 2.6, base);
    assert.equal(p.x, 1);
    assert.equal(p.y, 2.5);
  });

  it("rotates grid around origin", () => {
    const g = worldToGrid(15, 25, 10, 20, 30);
    const w = gridToWorld(g.x, g.y, 10, 20, 30);
    assert.ok(Math.abs(w.x - 15) < 1e-9);
    assert.ok(Math.abs(w.y - 25) < 1e-9);
  });

  it("snaps to asset edge", () => {
    const p = snapToAssets(5.1, 0.05, [{ cx: 0, cy: 0, length: 10, width: 4, rotationDeg: 0 }], 1);
    assert.ok(Math.abs(p.x - 5) < 1e-9);
  });

  it("nudge shift is 10 steps", () => {
    const settings = { ...base, step_x: 2, step_y: 3 };
    assert.deepEqual(nudgeDelta(1, 0, settings), { x: 2, y: 0 });
    assert.deepEqual(nudgeDelta(1, 0, settings, true), { x: 20, y: 0 });
  });

  it("magnet plus snap-to-asset prefers the asset centre", () => {
    const p = snapPoint(0.4, 0.4, { ...base, step_x: 1, step_y: 1, snap_to_asset: true }, [
      { cx: 0, cy: 0, length: 2, width: 2, rotationDeg: 0 },
    ]);
    assert.equal(p.x, 0);
    assert.equal(p.y, 0);
  });
});
