import React from 'react'
import { ratioColor } from './FrameView.jsx'

const mm = (v) => Math.round(v * 1000)
const secText = (s) =>
  s.d_start === s.d_end
    ? `${mm(s.d_start)} deep, web ${mm(s.tw)}, flange ${mm(s.bf)}×${mm(s.tf)}`
    : `${mm(s.d_start)}→${mm(s.d_end)} deep, web ${mm(s.tw)}, flange ${mm(s.bf)}×${mm(s.tf)}`
const SECTION_OF = { 1: 'column', 2: 'column', 5: 'rafter_eave', 8: 'rafter_eave', 6: 'rafter_ridge', 7: 'rafter_ridge' }

export function Summary({ result, input, label }) {
  const e = result.evaluation
  const area = input.span * input.bay_spacing
  return (
    <div className="cards">
      <div className="card"><span>{label} weight per frame</span><b>{e.weight_kg.toLocaleString()} kg</b></div>
      <div className="card"><span>Steel per floor area</span><b>{(e.weight_kg / area).toFixed(1)} kg/m²</b></div>
      <div className="card"><span>Max utilisation</span><b style={{ color: ratioColor(e.max_ratio) }}>{e.max_ratio.toFixed(2)}</b></div>
      <div className="card"><span>Ridge deflection</span><b>{e.ridge_deflection_mm} mm</b><em>{(e.deflection_ratio * 100).toFixed(0)}% of limit</em></div>
      <div className="card"><span>Eave sway</span><b>{e.eave_sway_mm} mm</b><em>{(e.sway_ratio * 100).toFixed(0)}% of limit</em></div>
      <div className="card"><span>Status</span><b className={e.feasible ? 'ok' : 'fail'}>{e.feasible ? 'Passes checks' : 'Fails checks'}</b></div>
    </div>
  )
}

export function MemberTable({ result }) {
  const { evaluation, design } = result
  return (
    <div className="panel">
      <h3>Members</h3>
      <table>
        <thead>
          <tr><th>Member</th><th>Section (mm)</th><th>Length (m)</th><th>Ratio</th><th>Governs</th></tr>
        </thead>
        <tbody>
          {evaluation.members.map((m) => (
            <tr key={m.member}>
              <td>M{m.member} {m.name}</td>
              <td>{secText(design[SECTION_OF[m.member]])}</td>
              <td>{m.length.toFixed(2)}</td>
              <td>
                <div className="bar"><div style={{ width: `${Math.min(m.ratio, 1.2) / 1.2 * 100}%`, background: ratioColor(m.ratio) }} /></div>
                {m.ratio.toFixed(3)}
              </td>
              <td className="small">{m.governing}<br />{m.combination}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">Rafter incline (splice) point at {(design.splice_ratio * 100).toFixed(1)}% of half-span from the column.</p>
    </div>
  )
}

export function Convergence({ history }) {
  if (!history?.length) return null
  const W = 360, H = 140, p = 30
  const ws = history.map((h) => h[1])
  const lo = Math.min(...ws), hi = Math.max(...ws)
  const X = (g) => p + ((g - 1) / Math.max(history.length - 1, 1)) * (W - 2 * p)
  const Y = (w) => H - p - ((w - lo) / Math.max(hi - lo, 1e-6)) * (H - 2 * p)
  const pts = history.map((h) => `${X(h[0])},${Y(h[1])}`).join(' ')
  const kg = (kn) => Math.round(kn / 9.80665 * 1000)
  return (
    <div className="panel">
      <h3>Optimiser convergence</h3>
      <svg viewBox={`0 0 ${W} ${H}`} className="conv">
        <polyline points={pts} fill="none" stroke="var(--accent)" strokeWidth="2" />
        <text x={p} y={16} className="dim">{kg(hi)} kg</text>
        <text x={W - p} y={H - 8} textAnchor="end" className="dim">{kg(lo)} kg at generation {history.length}</text>
      </svg>
    </div>
  )
}

export function Comparison({ rows }) {
  const valid = rows.filter((r) => r.result)
  if (valid.length < 2) return null
  const base = valid[0].result.evaluation.weight_kg
  return (
    <div className="panel">
      <h3>Comparison</h3>
      <table>
        <thead><tr><th>Design</th><th>Weight (kg)</th><th>Change</th><th>Max ratio</th><th>Passes</th></tr></thead>
        <tbody>
          {valid.map((r) => {
            const e = r.result.evaluation
            const ch = ((e.weight_kg - base) / base) * 100
            return (
              <tr key={r.label}>
                <td>{r.label}</td><td>{e.weight_kg.toLocaleString()}</td>
                <td>{r === valid[0] ? '–' : `${ch > 0 ? '+' : ''}${ch.toFixed(1)}%`}</td>
                <td>{e.max_ratio.toFixed(3)}</td><td>{e.feasible ? 'Yes' : 'No'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
