import { useEffect, useState } from 'react'
import { api, fmtDate } from '../api'
import { useAuth } from '../auth'
import { Alert, Badge, Card, Empty, Field, Loading, Modal, Page, useApi } from '../components'

function useRun() {
  const [msg, setMsg] = useState({})
  const run = async (fn, ok) => { try { const r = await fn(); setMsg({ success: ok }); return r } catch (e) { setMsg({ error: e.message }) } }
  return [msg, setMsg, run]
}

export function Users() {
  const { user: me } = useAuth()
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const [users, load] = useApi(`/api/admin/users?q=${encodeURIComponent(q)}&role=${role}`)
  const [form, setForm] = useState(null)
  const [msg, setMsg, run] = useRun()
  return (
    <Page title="Users" subtitle="Create, deactivate and delete accounts, and change roles."
      actions={<button className="btn" onClick={() => setForm({ email: '', name: '', role: 'instructor', password: '' })}>New user</button>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <Card>
        <div className="row">
          <Field label="Search"><input value={q} onChange={e => setQ(e.target.value)} placeholder="name or e-mail" /></Field>
          <Field label="Role"><select value={role} onChange={e => setRole(e.target.value)}><option value="">All</option><option value="student">Student</option><option value="instructor">Instructor / TA</option><option value="admin">Admin</option></select></Field>
        </div>
        {!users ? <Loading /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Name</th><th>E-mail</th><th>Role</th><th>Status</th><th>Created</th><th></th></tr></thead>
            <tbody>{users.map(u => (
              <tr key={u.id}><td>{u.name}</td><td>{u.email}</td>
                <td><select value={u.role} disabled={u.id === me.id} style={{ width: 150 }} onChange={e => run(() => api.put(`/api/admin/users/${u.id}`, { role: e.target.value }).then(load), 'Role changed (recorded in the audit log).')}>
                  <option value="student">Student</option><option value="instructor">Instructor / TA</option><option value="admin">Admin</option></select></td>
                <td>{u.active ? <Badge tone="ok">active</Badge> : <Badge tone="bad">deactivated</Badge>}{u.locked && <Badge tone="warn">locked</Badge>}</td>
                <td><small>{fmtDate(u.created_at)}</small></td>
                <td className="row">{u.id !== me.id && <>
                  <button className="btn ghost small" onClick={() => run(() => api.put(`/api/admin/users/${u.id}`, { active: !u.active }).then(load), u.active ? 'Deactivated.' : 'Activated.')}>{u.active ? 'Deactivate' : 'Activate'}</button>
                  <button className="btn ghost small" onClick={() => window.confirm(`Delete ${u.email}? This cannot be undone.`) && run(() => api.del(`/api/admin/users/${u.id}`).then(load), 'Deleted.')}>Delete</button></>}</td></tr>))}</tbody>
          </table></div>
        )}
      </Card>
      {form && (
        <Modal title="New user" onClose={() => setForm(null)}>
          <Field label="Name"><input value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="E-mail"><input value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} /></Field>
          <Field label="Role"><select value={form.role} onChange={e => setForm({ ...form, role: e.target.value })}><option value="student">Student</option><option value="instructor">Instructor / TA</option><option value="admin">Admin</option></select></Field>
          <Field label="Initial password" hint="At least 8 characters"><input value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} /></Field>
          <button className="btn" onClick={() => run(() => api.post('/api/admin/users', form).then(() => { setForm(null); load() }), 'User created.')}>Create</button>
        </Modal>
      )}
    </Page>
  )
}

export function Settings() {
  const [settings, loadS] = useApi('/api/admin/settings')
  const [langs, loadL] = useApi('/api/languages')
  const [s, setS] = useState(null)
  const [lang, setLang] = useState(null)
  const [msg, setMsg, run] = useRun()
  useEffect(() => { if (settings) setS(settings) }, [settings])
  if (!s || !langs) return <Loading />
  const FIELDS = [['default_time_limit_ms', 'Default time limit (ms)'], ['default_memory_mb', 'Default memory limit (MB)'], ['max_code_kb', 'Max code size (KB)'],
    ['email_domain', 'University e-mail domain for sign-up'], ['wait_alert_seconds', 'Alert when average wait exceeds (s)'], ['worker_count', 'Sandbox workers (on restart)']]
  return (
    <Page title="Languages & limits" subtitle="Supported languages and the platform defaults.">
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid side">
        <Card title="Languages" actions={<button className="btn small" onClick={() => setLang({ key: '', name: '', file_name: '', compile_cmd: '', run_cmd: '', enabled: true })}>Register language</button>}>
          <table><thead><tr><th>Language</th><th>File</th><th>Compile</th><th>Run</th><th>Status</th><th></th></tr></thead>
            <tbody>{langs.map(l => (
              <tr key={l.id}><td><b>{l.name}</b><div><small className="muted">{l.key}</small></div></td><td><code>{l.file_name}</code></td>
                <td><code>{l.compile_cmd || '—'}</code></td><td><code>{l.run_cmd}</code></td>
                <td>{l.enabled ? <Badge tone="ok">enabled</Badge> : <Badge>disabled</Badge>}</td>
                <td><button className="btn ghost small" onClick={() => setLang(l)}>Edit</button></td></tr>))}</tbody></table>
          <p className="muted" style={{ marginTop: 10 }}>Languages listed in <code>backend/app/languages.json</code> are added at start-up without code changes.</p>
        </Card>
        <Card title="Platform defaults">
          {FIELDS.map(([k, label]) => <Field key={k} label={label}><input value={s[k] ?? ''} onChange={e => setS({ ...s, [k]: e.target.value })} /></Field>)}
          <button className="btn" onClick={() => run(() => api.put('/api/admin/settings', s).then(loadS), 'Settings saved.')}>Save</button>
        </Card>
      </div>
      {lang && (
        <Modal title={lang.id ? `Edit ${lang.name}` : 'Register a language'} onClose={() => setLang(null)}>
          {[['key', 'Key (e.g. java)'], ['name', 'Display name'], ['file_name', 'Source file name (e.g. Main.java)'], ['compile_cmd', 'Compile command (empty if interpreted)'], ['run_cmd', 'Run command']].map(([k, label]) => (
            <Field key={k} label={label}><input value={lang[k]} onChange={e => setLang({ ...lang, [k]: e.target.value })} disabled={k === 'key' && !!lang.id} /></Field>))}
          <label className="check"><input type="checkbox" checked={lang.enabled} onChange={e => setLang({ ...lang, enabled: e.target.checked })} /> Enabled</label>
          <button className="btn" onClick={() => run(() => (lang.id ? api.put(`/api/admin/languages/${lang.id}`, lang) : api.post('/api/admin/languages', lang)).then(() => { setLang(null); loadL() }), 'Language saved.')}>Save</button>
        </Modal>
      )}
    </Page>
  )
}

export function Audit() {
  const [q, setQ] = useState('')
  const [action, setAction] = useState('')
  const [rows] = useApi(`/api/admin/audit?q=${encodeURIComponent(q)}&action=${action}`)
  const ACTIONS = ['login', 'login_failed', 'logout', 'register', 'password_reset', 'role_changed', 'grade_override', 'user_created', 'user_deactivated', 'user_activated', 'user_deleted', 'settings_changed', 'language_added', 'language_changed', 'worker_crash_simulated']
  return (
    <Page title="Audit log" subtitle="Logins, role changes and grade overrides.">
      <Card>
        <div className="row">
          <Field label="Search"><input value={q} onChange={e => setQ(e.target.value)} placeholder="e-mail or detail" /></Field>
          <Field label="Action"><select value={action} onChange={e => setAction(e.target.value)}><option value="">All</option>{ACTIONS.map(a => <option key={a}>{a}</option>)}</select></Field>
        </div>
        {!rows ? <Loading /> : !rows.length ? <Empty>No entries.</Empty> : (
          <table><thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th></tr></thead>
            <tbody>{rows.map(r => <tr key={r.id}><td><small>{fmtDate(r.created_at)}</small></td><td>{r.actor}</td><td><Badge tone={r.action.includes('fail') ? 'bad' : r.action === 'grade_override' || r.action === 'role_changed' ? 'warn' : 'info'}>{r.action}</Badge></td><td>{r.detail}</td></tr>)}</tbody></table>
        )}
      </Card>
    </Page>
  )
}

export function Stats() {
  const [s] = useApi('/api/admin/stats')
  if (!s) return <Loading />
  const max = Math.max(1, ...s.per_day.map(d => d.count))
  return (
    <Page title="Statistics" subtitle="Submissions per day and active users per course.">
      <div className="grid three" style={{ marginBottom: 18 }}>
        <div className="stat"><div className="v">{s.totals.users}</div><div className="l">Users</div></div>
        <div className="stat"><div className="v">{s.totals.courses}</div><div className="l">Courses</div></div>
        <div className="stat"><div className="v">{s.totals.submissions}</div><div className="l">Submissions</div></div>
      </div>
      <Card title="Submissions per day (last 14 days)">
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 6, height: 180, paddingTop: 10 }}>
          {s.per_day.map(d => (
            <div key={d.day} style={{ flex: 1, textAlign: 'center' }} title={`${d.day}: ${d.count}`}>
              <small>{d.count || ''}</small>
              <div style={{ height: (d.count / max) * 140, background: 'var(--brand)', borderRadius: 4, minHeight: d.count ? 4 : 1 }} />
              <small className="muted" style={{ fontSize: '.65rem' }}>{d.day.slice(5)}</small>
            </div>))}
        </div>
      </Card>
      <Card title="Active users per course (last 30 days)">
        <table><thead><tr><th>Course</th><th>Enrolled</th><th>Active</th><th></th></tr></thead>
          <tbody>{s.per_course.map(c => <tr key={c.course}><td>{c.course}</td><td>{c.enrolled}</td><td>{c.active}</td>
            <td style={{ width: '40%' }}><div className="bar" style={{ width: `${c.enrolled ? (100 * c.active) / c.enrolled : 0}%` }} /></td></tr>)}</tbody></table>
      </Card>
    </Page>
  )
}

export function Monitoring() {
  const [d, load] = useApi('/api/admin/monitoring')
  const [msg, setMsg, run] = useRun()
  useEffect(() => { const t = setInterval(load, 2000); return () => clearInterval(t) }, [load])
  if (!d) return <Loading />
  const slow = d.average_wait_seconds > d.wait_alert_seconds
  return (
    <Page title="System monitoring" subtitle="Sandbox workers, queue and alerts. Refreshes every 2 seconds.">
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid three" style={{ marginBottom: 18 }}>
        <div className="stat"><div className="v">{d.workers.filter(w => w.status !== 'down').length}/{d.workers.length}</div><div className="l">Workers up</div></div>
        <div className="stat"><div className="v">{d.queue_length}</div><div className="l">Waiting in queue</div></div>
        <div className="stat"><div className="v" style={{ color: slow ? 'var(--bad)' : undefined }}>{d.average_wait_seconds}s</div><div className="l">Average wait (alert above {d.wait_alert_seconds}s)</div></div>
      </div>
      <div className="grid two">
        <Card title="Sandbox workers">
          <table><thead><tr><th>Worker</th><th>Status</th><th>Job</th><th>Done</th><th>Restarts</th><th></th></tr></thead>
            <tbody>{d.workers.map(w => (
              <tr key={w.name}><td><b>{w.name}</b><div><small className="muted">heartbeat {fmtDate(w.last_heartbeat)}</small></div></td>
                <td><Badge tone={w.status === 'down' ? 'bad' : w.status === 'busy' ? 'warn' : 'ok'}>{w.status}</Badge></td>
                <td>{w.current_job ?? '—'}</td><td>{w.jobs_done}</td><td>{w.restarts}</td>
                <td><button className="btn ghost small" title="Demo: stop this worker to see the automatic restart" onClick={() => run(() => api.post(`/api/admin/workers/${w.name}/crash`), `${w.name} stopped. Watch it restart automatically.`)}>Simulate crash</button></td></tr>))}</tbody></table>
        </Card>
        <Card title="Alerts">
          {!d.alerts.length ? <Empty>No alerts.</Empty> : d.alerts.map(a => (
            <div key={a.id} className="list-item">
              <div><Badge tone={a.resolved ? 'info' : 'bad'}>{a.kind}</Badge> {a.message}<div><small className="muted">{fmtDate(a.created_at)}</small></div></div>
              {!a.resolved && <button className="btn ghost small" onClick={() => run(() => api.post(`/api/admin/alerts/${a.id}/resolve`).then(load), 'Resolved.')}>Resolve</button>}
            </div>))}
        </Card>
      </div>
      <Card title="Recent jobs">
        <table><thead><tr><th>Job</th><th>Submission</th><th>Status</th><th>Worker</th><th>Retries</th><th>Queued</th><th>Finished</th></tr></thead>
          <tbody>{d.jobs.map(j => <tr key={j.id}><td>{j.id}</td><td>#{j.submission_id}</td><td><Badge tone={j.status === 'done' ? 'ok' : j.status === 'failed' ? 'bad' : 'warn'}>{j.status}</Badge></td>
            <td>{j.worker}</td><td>{j.retries}</td><td><small>{fmtDate(j.enqueued_at)}</small></td><td><small>{fmtDate(j.finished_at)}</small></td></tr>)}</tbody></table>
      </Card>
    </Page>
  )
}

export function Outbox() {
  const [rows] = useApi('/api/admin/outbox')
  return (
    <Page title="E-mail outbox" subtitle="Every e-mail CodeLens sent through the mail gateway (reset links, roster invitations, alerts).">
      <Card>
        {!rows ? <Loading /> : !rows.length ? <Empty>No e-mails sent yet.</Empty> : rows.map(e => (
          <details key={e.id} className="list-item" style={{ display: 'block' }}>
            <summary><b>{e.subject}</b> → {e.to} <small className="muted">{fmtDate(e.created_at)}</small> {e.delivered ? <Badge tone="ok">sent by SMTP</Badge> : <Badge>stored</Badge>}</summary>
            <pre className="out">{e.body}</pre>
          </details>))}
      </Card>
    </Page>
  )
}
