import React from 'react'

const SECTION_OF = { 1: 'column', 2: 'column', 5: 'rafter_eave', 8: 'rafter_eave', 6: 'rafter_ridge', 7: 'rafter_ridge' }

export function ratioColor(r) {
  if (r > 1.0) return 'var(--bad)'
  if (r > 0.9) return 'var(--warn)'
  return 'var(--good)'
}

export default function FrameView({ result, title }) {
  if (!result) return null
  const { geometry, design, evaluation } = result
  const J = geometry.joints
  const xs = Object.values(J).map((p) => p[0])
  const ys = Object.values(J).map((p) => p[1])
  const W = 760, H = 380, pad = 50
  const spanX = Math.max(...xs) - Math.min(...xs)
  const spanY = Math.max(...ys)
  const s = Math.min((W - 2 * pad) / spanX, (H - 2 * pad) / (spanY + 1))
  const X = (x) => pad + (x - Math.min(...xs)) * s + ((W - 2 * pad) - spanX * s) / 2
  const Y = (y) => H - pad - y * s
  const ratio = Object.fromEntries(evaluation.members.map((m) => [m.member, m.ratio]))

  const polys = Object.entries(geometry.members).map(([m, [a, b]]) => {
    const sec = design[SECTION_OF[m]]
    const [x1, y1] = J[a]
    const [x2, y2] = J[b]
    const L = Math.hypot(x2 - x1, y2 - y1)
    let nx = -(y2 - y1) / L, ny = (x2 - x1) / L
    if (ny < 0 || (Math.abs(ny) < 1e-9 && nx > 0)) { nx = -nx; ny = -ny }   // keep a consistent side
    const d1 = sec.d_start / 2, d2 = sec.d_end / 2
    const pts = [
      [x1 + nx * d1, y1 + ny * d1], [x2 + nx * d2, y2 + ny * d2],
      [x2 - nx * d2, y2 - ny * d2], [x1 - nx * d1, y1 - ny * d1],
    ].map(([x, y]) => `${X(x)},${Y(y)}`).join(' ')
    return { m, pts, mid: [(x1 + x2) / 2, (y1 + y2) / 2], r: ratio[m] }
  })

  return (
    <div className="panel">
      {title && <h3>{title}</h3>}
      <svg viewBox={`0 0 ${W} ${H}`} className="frame" role="img" aria-label="Frame elevation">
        <line x1={X(Math.min(...xs)) - 20} x2={X(Math.max(...xs)) + 20} y1={Y(0)} y2={Y(0)} className="ground" />
        {polys.map((p) => (
          <g key={p.m}>
            <polygon points={p.pts} fill={ratioColor(p.r)} fillOpacity="0.25" stroke={ratioColor(p.r)} strokeWidth="1.5" />
            <text x={X(p.mid[0])} y={Y(p.mid[1]) - 14} textAnchor="middle" className="mlabel">
              M{p.m} · {p.r.toFixed(2)}
            </text>
          </g>
        ))}
        {[1, 2].map((j) => (
          <path key={j} d={`M${X(J[j][0])} ${Y(0)} l-8 14 h16 z`} className="support" />
        ))}
        <text x={X(spanX / 2)} y={H - 14} textAnchor="middle" className="dim">span {spanX.toFixed(2)} m</text>
      </svg>
      <p className="hint">Member depth drawn to scale. Labels show member number and utilisation ratio.</p>
    </div>
  )
}
