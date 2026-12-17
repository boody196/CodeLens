// Thin client for the CodeLens REST API. The session token is kept in localStorage.
const BASE = import.meta.env.VITE_API_URL || ''

export function getToken() { return localStorage.getItem('codelens_token') }
export function setToken(t) { t ? localStorage.setItem('codelens_token', t) : localStorage.removeItem('codelens_token') }

async function request(method, path, body, isForm) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = 'Bearer ' + token
  if (body && !isForm) headers['Content-Type'] = 'application/json'
  const res = await fetch(BASE + path, { method, headers, body: isForm ? body : body ? JSON.stringify(body) : undefined })
  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    setToken(null)
    window.dispatchEvent(new Event('codelens-logout'))
  }
  const type = res.headers.get('content-type') || ''
  const data = type.includes('json') ? await res.json() : await res.blob()
  if (!res.ok) {
    let msg = data?.detail || 'Something went wrong.'
    if (Array.isArray(msg)) msg = msg.map(d => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join(', ')
    throw new Error(msg)
  }
  return data
}

export const api = {
  get: p => request('GET', p),
  post: (p, b) => request('POST', p, b || {}),
  put: (p, b) => request('PUT', p, b || {}),
  del: p => request('DELETE', p),
  upload: (p, form) => request('POST', p, form, true),
  async download(p, filename) {
    const blob = await request('GET', p)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url; a.download = filename; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
}

export function fmtDate(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function timeLeft(iso) {
  const ms = new Date(iso) - new Date()
  if (ms < 0) return 'closed'
  const h = Math.floor(ms / 36e5)
  if (h >= 48) return `${Math.floor(h / 24)} days left`
  if (h >= 1) return `${h} h left`
  return `${Math.max(1, Math.floor(ms / 6e4))} min left`
}
