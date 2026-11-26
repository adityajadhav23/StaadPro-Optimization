async function req(path, opts = {}) {
  const r = await fetch(path, opts)
  if (!r.ok) {
    let msg = r.statusText
    try { msg = (await r.json()).detail || msg } catch { /* not json */ }
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  const type = r.headers.get('content-type') || ''
  return type.includes('json') ? r.json() : r.text()
}

const json = (body) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const api = {
  info: () => req('/api/info'),
  optimise: (input, mode) => req('/api/optimize', json({ input, mode })),
  job: (id) => req(`/api/jobs/${id}`),
  stdUrl: (id) => `/api/jobs/${id}/std`,
  exportStd: (input, design) => req('/api/export', json({ input, design })),
  parse: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return req('/api/parse', { method: 'POST', body: fd })
  },
}

export function download(text, name) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}
