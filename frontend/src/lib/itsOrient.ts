/** Tracker axis convention: rotation 0 = north-south, degrees clockwise from north. */

export const DEFAULT_NS_TOLERANCE_DEG = 5;

export function axisUnit(rotationDeg: number, yUp: boolean): [number, number] {
  const rad = (rotationDeg * Math.PI) / 180;
  const dx = Math.sin(rad);
  const dy = yUp ? Math.cos(rad) : -Math.cos(rad);
  return [dx, dy];
}

export function widthUnit(rotationDeg: number, yUp: boolean): [number, number] {
  const [ux, uy] = axisUnit(rotationDeg, yUp);
  return yUp ? [uy, -ux] : [-uy, ux];
}

export function nsDeviationDeg(rotationDeg: number): number {
  const a = Math.abs(rotationDeg) % 180;
  return Math.min(a, 180 - a);
}

export function isNsAxis(rotationDeg: number, toleranceDeg = DEFAULT_NS_TOLERANCE_DEG): boolean {
  return nsDeviationDeg(rotationDeg) <= toleranceDeg + 1e-9;
}
