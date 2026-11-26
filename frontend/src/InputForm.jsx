import React from 'react'

const GROUPS = [
  {
    title: 'Geometry',
    fields: [
      ['span', 'Width / clear span', 'm', 0.5],
      ['eave_height', 'Eave height', 'm', 0.25],
      ['bay_spacing', 'Gap between frames (bay)', 'm', 0.25],
      ['roof_slope', 'Roof slope (rise / run)', '', 0.01],
    ],
  },
  {
    title: 'Loads',
    fields: [
      ['dead_load', 'Dead load (sheeting, purlins)', 'kN/m²', 0.01],
      ['collateral_load', 'Collateral load', 'kN/m²', 0.01],
      ['live_load', 'Roof live load', 'kN/m²', 0.01],
      ['wind_pressure', 'Design wind pressure', 'kN/m²', 0.05],
    ],
  },
  {
    title: 'Design',
    fields: [
      ['fy', 'Steel yield strength Fy', 'MPa', 5],
      ['purlin_spacing', 'Purlin spacing', 'm', 0.1],
      ['girt_spacing', 'Girt spacing', 'm', 0.1],
      ['deflection_limit', 'Rafter deflection limit, span /', '', 10],
      ['sway_limit', 'Eave sway limit, height /', '', 10],
      ['target_ratio', 'Max utilisation ratio', '', 0.05],
    ],
  },
]

export default function InputForm({ value, onChange, onRun, running, onUpload, mode, setMode }) {
  const set = (k, v) => onChange({ ...value, [k]: v })
  const ridge = value.eave_height + (value.roof_slope * value.span) / 2
  const deg = (Math.atan(value.roof_slope) * 180) / Math.PI

  return (
    <form className="panel form" onSubmit={(e) => { e.preventDefault(); onRun() }}>
      <div className="row between">
        <h2>Frame parameters</h2>
        <label className="upload">
          Load .std
          <input type="file" accept=".std,.txt" onChange={(e) => e.target.files[0] && onUpload(e.target.files[0])} />
        </label>
      </div>
      <label className="field wide">
        <span>Project name</span>
        <input value={value.project_name} onChange={(e) => set('project_name', e.target.value)} />
      </label>

      {GROUPS.map((g) => (
        <fieldset key={g.title}>
          <legend>{g.title}</legend>
          {g.fields.map(([k, label, unit, step]) => (
            <label className="field" key={k}>
              <span>{label}{unit && <em> ({unit})</em>}</span>
              <input type="number" step={step} value={value[k]}
                onChange={(e) => set(k, e.target.value === '' ? '' : Number(e.target.value))} />
            </label>
          ))}
          {g.title === 'Geometry' && (
            <>
              <label className="field">
                <span>Base condition</span>
                <select value={value.base} onChange={(e) => set('base', e.target.value)}>
                  <option value="pinned">Pinned</option>
                  <option value="fixed">Fixed</option>
                </select>
              </label>
              <p className="hint">Ridge height {ridge.toFixed(3)} m, slope {deg.toFixed(1)}°. The rafter
                incline (splice) point is chosen by the optimiser.</p>
            </>
          )}
        </fieldset>
      ))}

      <div className="row">
        <label className="field">
          <span>Run mode</span>
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="quick">Quick (about 10 to 20 s)</option>
            <option value="thorough">Thorough (about 1 min)</option>
          </select>
        </label>
        <button type="submit" disabled={running}>{running ? 'Optimising…' : 'Optimise design'}</button>
      </div>
    </form>
  )
}
