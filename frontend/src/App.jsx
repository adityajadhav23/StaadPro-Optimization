import React, { useEffect, useRef, useState } from 'react'
import { api, download } from './api.js'
import InputForm from './InputForm.jsx'
import FrameView from './FrameView.jsx'
import { Summary, MemberTable, Convergence, Comparison } from './Results.jsx'

const DEFAULTS = {
  project_name: 'Portal frame', span: 30, eave_height: 9, bay_spacing: 6, roof_slope: 0.1,
  dead_load: 0.15, collateral_load: 0.1, live_load: 0.75, wind_pressure: 1.0, fy: 345, fu: 450,
  base: 'pinned', purlin_spacing: 1.5, girt_spacing: 1.5, deflection_limit: 180, sway_limit: 150,
  target_ratio: 1.0,
}

export default function App() {
  const [input, setInput] = useState(DEFAULTS)
  const [mode, setMode] = useState('quick')
  const [job, setJob] = useState(null)
  const [original, setOriginal] = useState(null)
  const [notes, setNotes] = useState([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState(null)
  const timer = useRef(null)

  useEffect(() => { api.info().then(setInfo).catch(() => {}) }, [])
  useEffect(() => () => clearInterval(timer.current), [])

  const run = async () => {
    setError('')
    try {
      const { job_id } = await api.optimise(input, mode)
      setJob({ id: job_id, status: 'running', progress: 0 })
      clearInterval(timer.current)
      timer.current = setInterval(async () => {
        try {
          const j = await api.job(job_id)
          setJob(j)
          if (j.status !== 'running') clearInterval(timer.current)
          if (j.status === 'error') setError(j.error)
        } catch (e) { clearInterval(timer.current); setError(e.message) }
      }, 700)
    } catch (e) { setError(e.message) }
  }

  const upload = async (file) => {
    setError('')
    try {
      const r = await api.parse(file)
      setInput({ ...DEFAULTS, ...r.input, project_name: file.name.replace(/\.(std|txt)$/i, '') })
      setOriginal(r.original || null)
      setNotes([...(r.notes || []), `${r.load_cases} load cases, ${r.combinations} combinations, code: ${r.design_code || 'n/a'}`])
      setJob(null)
    } catch (e) { setError(`Could not read file: ${e.message}`) }
  }

  const res = job?.result
  const running = job?.status === 'running'

  return (
    <div className="app">
      <header>
        <h1>StaadOpt</h1>
        <p>Optimised steel portal frames with STAAD.Pro export
          {info && <span className="tag">dataset: {info.dataset_rows} designs</span>}</p>
      </header>
      <main>
        <aside>
          <InputForm value={input} onChange={setInput} onRun={run} running={running}
            onUpload={upload} mode={mode} setMode={setMode} />
          {notes.length > 0 && (
            <div className="panel notes"><h3>From uploaded file</h3><ul>{notes.map((n) => <li key={n}>{n}</li>)}</ul></div>
          )}
        </aside>
        <section className="results">
          {error && <div className="error">{error}</div>}
          {running && (
            <div className="panel">
              <h3>Optimising…</h3>
              <div className="bar big"><div style={{ width: `${(job.progress || 0) * 100}%` }} /></div>
              {job.best_weight_kg && <p>Best so far: {job.best_weight_kg.toLocaleString()} kg</p>}
            </div>
          )}
          {!res && !running && original && <><Summary result={original} input={input} label="Uploaded" /><FrameView result={original} title="Uploaded design" /><MemberTable result={original} /></>}
          {!res && !running && !original && (
            <div className="panel empty">
              <h3>Enter the frame parameters and press Optimise</h3>
              <p>Or load an existing .std file to pre-fill the form and compare against its sections.</p>
            </div>
          )}
          {res && (
            <>
              <div className="row between">
                <h2>Optimised design</h2>
                <div className="row">
                  <a className="button" href={api.stdUrl(job.id)} download>Download .std</a>
                  <button className="secondary" onClick={() => download(JSON.stringify(job, null, 2), `${input.project_name}.json`)}>Download JSON</button>
                </div>
              </div>
              <Summary result={res} input={input} label="Optimised" />
              <FrameView result={res} />
              <MemberTable result={res} />
              <div className="grid2">
                <Convergence history={job.history} />
                <Comparison rows={[
                  { label: 'Uploaded design', result: original },
                  { label: 'ML estimate', result: job.ml_estimate },
                  { label: 'Optimised', result: res },
                ]} />
              </div>
              <p className="hint">{job.evaluations} designs checked in {job.seconds} s. Preliminary design from
                simplified AISC 360-10 ASD checks: open the .std in STAAD.Pro and run CHECK CODE before use.</p>
            </>
          )}
        </section>
      </main>
    </div>
  )
}
