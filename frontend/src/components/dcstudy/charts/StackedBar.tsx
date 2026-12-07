import type { AlternativeResult } from "../../../types/dcStudy";

const COLORS: Record<string, string> = {
  cable: "#3dcc8c",
  box: "#60a5fa",
  harness: "#fbbf24",
  conduit: "#a78bfa",
  trench: "#f472b6",
  support: "#22d3ee",
  labor: "#fb7185",
  its: "#4ade80",
  other: "#8b93a7",
};

export function CapexStackedBar({ results }: { results: AlternativeResult[] }) {
  const cats = Array.from(new Set(results.flatMap((r) => Object.keys(r.capex_by_category || {}))));
  const max = Math.max(1, ...results.map((r) => r.capex_total));
  const h = Math.max(160, results.length * 28 + 40);
  const w = 520;
  const barH = 16;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label="CAPEX apilado">
      <rect width={w} height={h} fill="#141820" />
      {results.map((r, i) => {
        let x = 90;
        const y = 20 + i * 28;
        const entries = Object.entries(r.capex_by_category || {});
        return (
          <g key={r.alternative_id}>
            <text x={4} y={y + 12} fill="#e8eaef" fontSize={10}>
              {r.alternative_id}
            </text>
            {entries.map(([cat, val]) => {
              const ww = (val / max) * (w - 120);
              const node = (
                <rect key={cat} x={x} y={y} width={Math.max(ww, 0)} height={barH} fill={COLORS[cat] || "#8b93a7"} />
              );
              x += ww;
              return node;
            })}
          </g>
        );
      })}
      {cats.map((c, i) => (
        <g key={c} transform={`translate(${90 + i * 70}, ${h - 16})`}>
          <rect width={8} height={8} fill={COLORS[c] || "#8b93a7"} />
          <text x={12} y={8} fill="#8b93a7" fontSize={9}>
            {c}
          </text>
        </g>
      ))}
    </svg>
  );
}
