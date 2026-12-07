import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { gridToWorld, nudgeDelta, snapPoint, snapToGrid, snapToAssets, worldToGrid } from "../src/lib/itsSnap.ts";
import { alignPoses, distributePoses, gridNm, rowEw, stackNs } from "../src/lib/itsArrange.ts";
import { axisUnit, nsDeviationDeg } from "../src/lib/itsOrient.ts";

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

describe("N-S orientation", () => {
  it("rotation 0 axis is north on a Y-down canvas", () => {
    const [dx, dy] = axisUnit(0, false);
    assert.ok(Math.abs(dx) < 1e-9);
    assert.equal(dy, -1);
    assert.equal(nsDeviationDeg(0), 0);
    assert.equal(nsDeviationDeg(90), 90);
  });
});

describe("arrange math", () => {
  const items = [
    { id: "a", cx: 0, cy: 0, length: 10, width: 2, rotation: 0 },
    { id: "b", cx: 4, cy: 1, length: 10, width: 2, rotation: 0 },
    { id: "c", cx: 1, cy: 3, length: 10, width: 2, rotation: 0 },
  ];
  it("stacks N-S from the first tracker", () => {
    const poses = Object.fromEntries(stackNs(items, ["a", "b", "c"], { gap: 0.5, yUp: false }).map((p) => [p.id, p]));
    assert.equal(poses.a.y, 0);
    assert.equal(poses.b.x, 0);
    assert.equal(poses.b.y, 10.5);
    assert.equal(poses.c.y, 21);
  });
  it("rows E-W at pitch", () => {
    const poses = Object.fromEntries(rowEw(items, ["a", "b", "c"], { pitch: 3 }).map((p) => [p.id, p]));
    assert.equal(poses.b.x, 3);
    assert.equal(poses.c.x, 6);
    assert.equal(poses.b.y, 0);
  });
  it("grids 2 columns", () => {
    const extra = { id: "d", cx: 2, cy: 2, length: 10, width: 2, rotation: 0 };
    const poses = Object.fromEntries(
      gridNm([...items, extra], ["a", "b", "c", "d"], { columns: 2, pitchX: 4, gapY: 1, yUp: false }).map((p) => [p.id, p]),
    );
    assert.equal(poses.c.x, 0);
    assert.equal(poses.c.y, 11);
  });
  it("aligns left and distributes X", () => {
    const left = alignPoses(items, "left");
    assert.ok(left.every((p) => p.x === 0));
    const dist = Object.fromEntries(distributePoses(items, "x").map((p) => [p.id, p]));
    assert.equal(dist.a.x, 0);
    assert.equal(dist.b.x, 4);
    assert.equal(dist.c.x, 2);
  });
});
