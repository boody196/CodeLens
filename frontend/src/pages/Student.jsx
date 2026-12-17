import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate, timeLeft } from '../api'
import { useAuth } from '../auth'
import { Alert, Badge, Card, CodeEditor, Empty, Field, Loading, Page, Score, Sparkline, Verdict, useApi } from '../components'

export function StudentHome() {
  const { user } = useAuth()
  const nav = useNavigate()
  const [courses, loadCourses] = useApi('/api/courses')
  const [upcoming] = useApi('/api/me/assignments')
  const [subs] = useApi('/api/me/submissions')
  const [weak] = useApi('/api/me/weakspots')
  const [code, setCode] = useState('')
  const [msg, setMsg] = useState({})
  const join = async e => {
    e.preventDefault()
    try { const c = await api.post('/api/courses/join', { join_code: code }); setMsg({ success: `You joined ${c.code} ${c.name}.` }); setCode(''); loadCourses() } catch (err) { setMsg({ error: err.message }) }
  }
  const open = upcoming?.filter(a => !a.is_past_deadline) || []
  return (
    <Page title={`Hello, ${user.name.split(' ')[0]}`} subtitle="Your courses, upcoming deadlines and latest results.">
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid three" style={{ marginBottom: 18 }}>
        <div className="stat"><div className="v">{courses?.length ?? '–'}</div><div className="l">Courses</div></div>
        <div className="stat"><div className="v">{open.length}</div><div className="l">Open assignments</div></div>
        <div className="stat"><div className="v">{subs?.length ?? '–'}</div><div className="l">Submissions</div></div>
      </div>
      <div className="grid side">
        <div>
          <Card title="Upcoming deadlines">
            {!upcoming ? <Loading /> : !open.length ? <Empty>No open assignments.</Empty> : open.map(a => (
              <div key={a.id} className="list-item">
                <div><Link to={`/assignments/${a.id}`}><b>{a.title}</b></Link><div><small className="muted">{a.course} · {a.language} · due {fmtDate(a.deadline)}</small></div></div>
                <div className="row"><Badge tone={timeLeft(a.deadline).includes('h') || timeLeft(a.deadline).includes('min') ? 'warn' : 'info'}>{timeLeft(a.deadline)}</Badge><Score value={a.my_best} /></div>
              </div>
            ))}
          </Card>
          <Card title="Latest submissions" actions={<Link to="/submissions">See all</Link>}>
            {!subs ? <Loading /> : !subs.length ? <Empty>You have not submitted anything yet.</Empty> : (
              <table><tbody>{subs.slice(0, 6).map(s => (
                <tr key={s.id} className="click" onClick={() => nav(`/submissions/${s.id}`)}>
                  <td>#{s.id}</td><td>{s.assignment}</td><td><Verdict v={s.verdict} status={s.status} /></td><td><Score value={s.final_score} /></td><td><small className="muted">{fmtDate(s.created_at)}</small></td>
                </tr>))}</tbody></table>
            )}
          </Card>
        </div>
        <div>
          <Card title="My courses">
            {courses?.map(c => (
              <Link key={c.id} to={`/courses/${c.id}`} className="list-item course-card">
                <div><div className="code">{c.code}</div><b>{c.name}</b><div><small className="muted">{c.semester} · {c.owner}</small></div></div>
                {c.archived && <Badge>archived</Badge>}
              </Link>
            ))}
            <form onSubmit={join} style={{ marginTop: 12 }}>
              <Field label="Join a course" hint="Ask your instructor for the join code."><input value={code} onChange={e => setCode(e.target.value)} placeholder="e.g. CSE111" /></Field>
              <button className="btn" disabled={!code.trim()}>Join</button>
            </form>
          </Card>
          <Card title="Your top weak spots" actions={<Link to="/progress">Details</Link>}>
            {!weak ? <Loading /> : !weak.top3.length ? <p className="muted">No repeated mistakes yet.</p> : weak.top3.map(w => (
              <div key={w.key} className="list-item"><span>{w.name}</span><Badge tone="warn">{w.count}×</Badge></div>
            ))}
          </Card>
        </div>
      </div>
    </Page>
  )
}

export function CoursePage() {
  const { id } = useParams()
  const [course] = useApi(`/api/courses/${id}`)
  const [assignments] = useApi(`/api/courses/${id}/assignments`)
  const [news] = useApi(`/api/courses/${id}/announcements`)
  if (!course) return <Loading />
  return (
    <Page title={`${course.code} ${course.name}`} subtitle={`${course.semester} · ${course.owner}`} back={['/home', 'Dashboard']}>
      {course.archived && <Alert error="This course is archived. You can read it but not submit." />}
      <div className="grid side">
        <Card title="Assignments">
          {!assignments ? <Loading /> : !assignments.length ? <Empty>No assignments published yet.</Empty> : (
            <table><thead><tr><th>Assignment</th><th>Language</th><th>Deadline</th><th>Attempts</th><th>Best</th></tr></thead>
              <tbody>{assignments.map(a => (
                <tr key={a.id}><td><Link to={`/assignments/${a.id}`}>{a.title}</Link></td><td>{a.language}</td>
                  <td>{fmtDate(a.deadline)}<div><small className="muted">{timeLeft(a.deadline)}</small></div></td>
                  <td>{a.my_count}/{a.max_submissions}</td><td><Score value={a.my_best} /></td></tr>))}</tbody></table>
          )}
        </Card>
        <Card title="Announcements">
          {!news?.length ? <p className="muted">No announcements.</p> : news.map(n => (
            <div key={n.id} className="list-item" style={{ display: 'block' }}><b>{n.title}</b><div className="statement">{n.body}</div><small className="muted">{n.author} · {fmtDate(n.created_at)}</small></div>
          ))}
        </Card>
      </div>
    </Page>
  )
}

export function AssignmentPage() {
  const { id } = useParams()
  const nav = useNavigate()
  const [a, loadA] = useApi(`/api/assignments/${id}`)
  const [subs] = useApi(`/api/me/submissions?assignment_id=${id}`)
  const [code, setCode] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!a) return <Loading />
  const value = code ?? (a.starter_code || '')
  const closed = a.is_past_deadline && !a.late_allowed
  const submit = async () => {
    setBusy(true); setError('')
    try { const r = await api.post(`/api/assignments/${id}/submissions`, { code: value, language: a.language }); nav(`/submissions/${r.ticket}`) } catch (e) { setError(e.message); loadA() } finally { setBusy(false) }
  }
  const upload = async e => {
    const file = e.target.files[0]; if (!file) return
    const form = new FormData(); form.append('file', file)
    setBusy(true); setError('')
    try { const r = await api.upload(`/api/assignments/${id}/submissions/file`, form); nav(`/submissions/${r.ticket}`) } catch (err) { setError(err.message) } finally { setBusy(false); e.target.value = '' }
  }
  return (
    <Page title={a.title} subtitle={`${a.course} · ${a.language === 'cpp' ? 'C++' : 'Python'} · due ${fmtDate(a.deadline)} (${timeLeft(a.deadline)})`} back={[`/courses/${a.course_id}`, a.course]}>
      <div className="grid two">
        <div>
          <Card title="Problem">
            <div className="statement">{a.statement}</div>
            <p className="muted" style={{ marginTop: 12 }}>Time limit {a.time_limit_ms} ms · memory {a.memory_mb} MB · {a.my_count}/{a.max_submissions} submissions used
              {a.late_allowed && <> · late submissions lose {a.late_penalty_pct}% per day</>}</p>
          </Card>
          <Card title="Public tests">
            {a.tests.filter(t => !t.hidden).map((t, i) => (
              <div key={t.id} className="grid two" style={{ gap: 10 }}>
                <div><small>Input {i + 1}</small><pre className="out">{t.input}</pre></div>
                <div><small>Expected output</small><pre className="out">{t.expected_output}</pre></div>
              </div>
            ))}
            <p className="muted">{a.tests.filter(t => t.hidden).length} hidden tests are also used for grading.</p>
          </Card>
          <Card title="My submissions">
            {!subs?.length ? <p className="muted">None yet.</p> : (
              <table><tbody>{subs.map(s => (
                <tr key={s.id}><td><Link to={`/submissions/${s.id}`}>#{s.id}</Link></td><td><Verdict v={s.verdict} status={s.status} /></td><td><Score value={s.final_score} /></td><td><small className="muted">{fmtDate(s.created_at)}</small></td></tr>
              ))}</tbody></table>
            )}
          </Card>
        </div>
        <div>
          <Card title="Your solution" actions={<label className="btn ghost small">Upload file<input type="file" accept=".py,.cpp,.cc" hidden onChange={upload} disabled={closed} /></label>}>
            <Alert error={error} />
            {closed && <Alert error="The deadline has passed and late submissions are not allowed." />}
            <CodeEditor value={value} onChange={setCode} rows={22} />
            <div className="row" style={{ marginTop: 12, justifyContent: 'space-between' }}>
              <small className="muted">{a.language === 'cpp' ? 'C++17, read from cin, write to cout' : 'Python 3, read with input(), write with print()'}</small>
              <button className="btn" onClick={submit} disabled={busy || closed || !value.trim()}>{busy ? 'Submitting…' : 'Submit'}</button>
            </div>
          </Card>
        </div>
      </div>
    </Page>
  )
}

export function MySubmissions() {
  const [subs] = useApi('/api/me/submissions')
  const [filter, setFilter] = useState('')
  const rows = subs?.filter(s => !filter || s.verdict === filter) || []
  return (
    <Page title="My submissions" subtitle="Every submission with its status, score, time and code."
      actions={<select value={filter} onChange={e => setFilter(e.target.value)} style={{ width: 200 }}>
        <option value="">All verdicts</option>{['Accepted', 'Wrong Answer', 'Runtime Error', 'Time Limit', 'Memory Limit', 'Compile Error'].map(v => <option key={v}>{v}</option>)}
      </select>}>
      <Card>
        {!subs ? <Loading /> : !rows.length ? <Empty>No submissions.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>#</th><th>Assignment</th><th>Language</th><th>Status</th><th>Score</th><th>Misconceptions</th><th>Submitted</th></tr></thead>
            <tbody>{rows.map(s => (
              <tr key={s.id}><td><Link to={`/submissions/${s.id}`}>#{s.id}</Link></td><td>{s.assignment}</td><td>{s.language}</td>
                <td><Verdict v={s.verdict} status={s.status} /></td><td><Score value={s.final_score} /></td>
                <td>{s.tags.filter(t => t !== 'unclassified').map(t => <Badge key={t} tone="warn">{t.replaceAll('_', ' ')}</Badge>)}</td>
                <td><small>{fmtDate(s.created_at)}</small></td></tr>))}</tbody>
          </table></div>
        )}
      </Card>
    </Page>
  )
}

export function Progress() {
  const [weak] = useApi('/api/me/weakspots')
  const [prog] = useApi('/api/me/progress')
  if (!weak || !prog) return <Loading />
  const max = Math.max(1, ...weak.categories.map(c => c.count))
  return (
    <Page title="Weak spots & progress" subtitle="Which mistakes you repeat, whether they fade, and your scores per assignment.">
      <div className="grid three" style={{ marginBottom: 18 }}>
        {weak.top3.length ? weak.top3.map((w, i) => (
          <div key={w.key} className="stat"><div className="l">Weak spot #{i + 1}</div><div className="v" style={{ fontSize: '1.2rem' }}>{w.name}</div><div className="l">{w.count} times</div></div>
        )) : <div className="stat"><div className="l">No weak spots yet. Keep submitting!</div></div>}
      </div>
      <Card title="Misconceptions over time">
        {!weak.categories.length ? <Empty>No tagged failures yet.</Empty> : (
          <table><thead><tr><th>Misconception</th><th>Count</th><th>Trend by week ({weak.weeks[0]} → {weak.weeks.at(-1)})</th><th>Submissions</th></tr></thead>
            <tbody>{weak.categories.map(c => (
              <tr key={c.key}><td><b>{c.name}</b></td>
                <td style={{ width: 160 }}><div className="bar" style={{ width: `${(c.count / max) * 100}%` }} /> <small>{c.count}</small></td>
                <td><Sparkline values={c.trend} /></td>
                <td>{c.submissions.map(s => <Link key={s.id} to={`/submissions/${s.id}`} style={{ marginRight: 8 }}>#{s.id}</Link>)}</td></tr>))}</tbody></table>
        )}
      </Card>
      <Card title="Progress per assignment">
        <table><thead><tr><th>Assignment</th><th>Course</th><th>Attempts</th><th>Best score</th><th>Mistakes seen</th></tr></thead>
          <tbody>{prog.map(p => (
            <tr key={p.assignment_id}><td><Link to={`/assignments/${p.assignment_id}`}>{p.assignment}</Link></td><td>{p.course}</td><td>{p.attempts}</td>
              <td><Score value={p.best} /></td><td>{Object.entries(p.tags).map(([k, v]) => <Badge key={k} tone="warn">{k.replaceAll('_', ' ')} ×{v}</Badge>)}</td></tr>))}</tbody></table>
      </Card>
    </Page>
  )
}
