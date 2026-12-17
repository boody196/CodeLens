import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { api } from './api'
import { homeFor, useAuth } from './auth'

const NAV = {
  student: [
    ['/home', 'Dashboard'], ['/submissions', 'My submissions'], ['/progress', 'Weak spots & progress'],
  ],
  instructor: [
    ['/staff', 'My courses'], ['/staff/rereviews', 'Re-review requests'], ['/staff/catalog', 'Misconception catalog'],
  ],
  admin: [
    ['/admin', 'Users'], ['/admin/monitoring', 'Monitoring'], ['/admin/settings', 'Languages & limits'],
    ['/admin/audit', 'Audit log'], ['/admin/stats', 'Statistics'], ['/admin/outbox', 'E-mail outbox'], ['/staff', 'Courses'],
  ],
}

const ROLE_LABEL = { student: 'Student', instructor: 'Instructor / TA', admin: 'Admin' }

export function Layout() {
  const { user, logout } = useAuth()
  const [unread, setUnread] = useState(0)
  const nav = useNavigate()
  useEffect(() => {
    if (!user) return
    const load = () => api.get('/api/notifications').then(n => setUnread(n.filter(x => !x.read).length)).catch(() => {})
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [user])
  if (!user) return <Navigate to="/login" replace />
  return (
    <div className="shell">
      <aside className="sidebar">
        <Link to={homeFor(user.role)} className="brand"><Logo /> CodeLens</Link>
        <div className="role-pill">{ROLE_LABEL[user.role]}</div>
        <nav>
          {NAV[user.role].map(([to, label]) => (
            <NavLink key={to} to={to} end>{label}</NavLink>
          ))}
          <NavLink to="/notifications">Notifications {unread > 0 && <span className="count">{unread}</span>}</NavLink>
          <NavLink to="/profile">Profile</NavLink>
        </nav>
        <div className="sidebar-foot">
          <div className="me">{user.name}<small>{user.email}</small></div>
          <button className="btn ghost small" onClick={async () => { await logout(); nav('/login') }}>Log out</button>
        </div>
      </aside>
      <main className="content"><Outlet /></main>
    </div>
  )
}

export function RequireRole({ roles, children }) {
  const { user } = useAuth()
  if (!user) return <Navigate to="/login" replace />
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />
  return children
}

export function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="7" fill="#1f4bd8" />
      <circle cx="14" cy="14" r="7" fill="none" stroke="#fff" strokeWidth="3" /><path d="M19 19l6 6" stroke="#fff" strokeWidth="3" strokeLinecap="round" /></svg>
  )
}

export function Page({ title, subtitle, actions, children, back }) {
  return (
    <div className="page">
      {back && <Link className="back" to={back[0]}>← {back[1]}</Link>}
      <div className="page-head">
        <div><h1>{title}</h1>{subtitle && <p className="muted">{subtitle}</p>}</div>
        {actions && <div className="actions">{actions}</div>}
      </div>
      {children}
    </div>
  )
}

export function Card({ title, actions, children, className = '' }) {
  return (
    <section className={'card ' + className}>
      {(title || actions) && <div className="card-head"><h2>{title}</h2>{actions}</div>}
      {children}
    </section>
  )
}

const VERDICT_CLASS = {
  Accepted: 'ok', 'Wrong Answer': 'bad', 'Runtime Error': 'bad', 'Time Limit': 'warn', 'Memory Limit': 'warn',
  'Compile Error': 'bad', 'System Error': 'bad',
}
export function Verdict({ v, status }) {
  if (status && status !== 'done') return <span className={'badge ' + (status === 'failed' ? 'bad' : 'info')}>{status}</span>
  return <span className={'badge ' + (VERDICT_CLASS[v] || 'info')}>{v || '—'}</span>
}

export function Badge({ children, tone = 'info' }) {
  return <span className={'badge ' + tone}>{children}</span>
}

export function Score({ value }) {
  if (value === null || value === undefined) return <span className="muted">—</span>
  const tone = value >= 90 ? 'ok' : value >= 50 ? 'warn' : 'bad'
  return <span className={'score ' + tone}>{Number(value).toFixed(value % 1 ? 1 : 0)}</span>
}

export function Alert({ error, success, onClose }) {
  if (!error && !success) return null
  return <div className={'alert ' + (error ? 'error' : 'success')}>{error || success}{onClose && <button onClick={onClose}>×</button>}</div>
}

export function Loading() { return <div className="loading">Loading…</div> }
export function Empty({ children }) { return <div className="empty">{children}</div> }

export function CodeEditor({ value, onChange, readOnly, rows = 16, highlight = [] }) {
  const ref = useRef(null)
  const gutter = useRef(null)
  const lines = (value || '').split('\n').length
  const onKey = e => {
    if (e.key === 'Tab' && !readOnly) {
      e.preventDefault()
      const el = e.target, s = el.selectionStart, en = el.selectionEnd
      const next = value.slice(0, s) + '    ' + value.slice(en)
      onChange(next)
      requestAnimationFrame(() => { el.selectionStart = el.selectionEnd = s + 4 })
    }
  }
  return (
    <div className="editor">
      <pre className="gutter" ref={gutter}>{Array.from({ length: Math.max(lines, rows) }, (_, i) => (
        <span key={i} className={highlight.includes(i + 1) ? 'hl' : ''}>{i + 1}{'\n'}</span>))}</pre>
      <textarea ref={ref} value={value} readOnly={readOnly} spellCheck={false} rows={rows}
        onChange={e => onChange?.(e.target.value)} onKeyDown={onKey}
        onScroll={e => { if (gutter.current) gutter.current.scrollTop = e.target.scrollTop }} />
    </div>
  )
}

export function CodeView({ code, highlight = new Set(), id }) {
  return (
    <pre className="codeview" id={id}>{(code || '').split('\n').map((ln, i) => (
      <div key={i} className={highlight.has(i + 1) ? 'line hl' : 'line'}><span className="ln">{i + 1}</span>{ln || ' '}</div>
    ))}</pre>
  )
}

// Loads data from the API and re-loads on demand.
export function useApi(path, deps = []) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    if (!path) return Promise.resolve()
    return api.get(path).then(d => { setData(d); setError('') }).catch(e => setError(e.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])
  useEffect(() => { load() }, [load])
  return [data, load, error, setData]
}

export function Field({ label, children, hint }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small className="muted">{hint}</small>}</label>
}

export function Tabs({ tabs, value, onChange }) {
  return <div className="tabs">{tabs.map(([k, label]) => <button key={k} className={value === k ? 'active' : ''} onClick={() => onChange(k)}>{label}</button>)}</div>
}

export function Modal({ title, children, onClose }) {
  return (
    <div className="modal-bg" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="card-head"><h2>{title}</h2><button className="btn ghost small" onClick={onClose}>×</button></div>
        {children}
      </div>
    </div>
  )
}

export function Sparkline({ values, width = 120, height = 28 }) {
  if (!values?.length) return null
  const max = Math.max(1, ...values)
  const step = values.length > 1 ? width / (values.length - 1) : width
  const pts = values.map((v, i) => `${i * step},${height - 3 - (v / max) * (height - 6)}`).join(' ')
  return <svg width={width} height={height} className="spark"><polyline points={pts} fill="none" stroke="currentColor" strokeWidth="2" /></svg>
}
