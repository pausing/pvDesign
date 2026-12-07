import type { AlternativeResult } from "../../../types/dcStudy";

export function CapexLossScatter({ results }: { results: AlternativeResult[] }) {
  const w = 420;
  const h = 260;
  const pad = 36;
  if (!results.length) return <p className="text-[12px] text-muted">—</p>;
  const xs = results.map((r) => r.capex_total);
  const ys = results.map((r) => r.npv_losses);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs) || 1;
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys) || 1;
  const sx = (v: number) => pad + ((v - minX) / (maxX - minX || 1)) * (w - 2 * pad);
  const sy = (v: number) => h - pad - ((v - minY) / (maxY - minY || 1)) * (h - 2 * pad);
  const ranked = [...results].filter((r) => r.feasible).sort((a, b) => a.tco - b.tco);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full max-w-[420px]" role="img" aria-label="CAPEX vs NPV">
      <rect x={0} y={0} width={w} height={h} fill="#141820" />
      <line x1={pad} y1={h - pad} x2={w - 12} y2={h - pad} stroke="#2a3140" />
      <line x1={pad} y1={12} x2={pad} y2={h - pad} stroke="#2a3140" />
      {results.map((r) => (
        <circle
          key={r.alternative_id}
          cx={sx(r.capex_total)}
          cy={sy(r.npv_losses)}
          r={5}
          fill={r.feasible ? "#3dcc8c" : "#e05a5a"}
        />
      ))}
      {ranked.map((r, i) => (
        <text key={`t-${r.alternative_id}`} x={sx(r.capex_total) + 6} y={sy(r.npv_losses) - 6} fill="#e8eaef" fontSize={10}>
          {i === 0 ? "★ " : ""}
          {r.alternative_id}
        </text>
      ))}
      <text x={w / 2} y={h - 8} fill="#8b93a7" fontSize={10} textAnchor="middle">
        CAPEX
      </text>
      <text x={12} y={16} fill="#8b93a7" fontSize={10}>
        VPN pérdidas
      </text>
    </svg>
  );
}
