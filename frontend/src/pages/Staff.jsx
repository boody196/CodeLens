import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate } from '../api'
import { Alert, Badge, Card, CodeEditor, CodeView, Empty, Field, Loading, Modal, Page, Score, Tabs, Verdict, useApi } from '../components'

function toLocalInput(iso) {
  const d = iso ? new Date(iso) : new Date(Date.now() + 7 * 864e5)
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function useMsg() {
  const [msg, setMsg] = useState({})
  const run = async (fn, ok) => {
    try { const r = await fn(); setMsg({ success: typeof ok === 'function' ? ok(r) : ok }); return r } catch (e) { setMsg({ error: e.message }) }
  }
  return [msg, setMsg, run]
}

export function StaffHome() {
  const [courses, load] = useApi('/api/courses')
  const [f, setF] = useState({ name: '', code: '', semester: 'Fall 2026' })
  const [msg, setMsg, run] = useMsg()
  const create = e => { e.preventDefault(); run(() => api.post('/api/courses', f).then(() => { setF({ ...f, name: '', code: '' }); load() }), 'Course created.') }
  return (
    <Page title="My courses" subtitle="Courses you teach or assist.">
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid side">
        <div className="grid two">
          {!courses ? <Loading /> : courses.length === 0 ? <Empty>No courses yet. Create one.</Empty> : courses.map(c => (
            <Link key={c.id} to={`/staff/courses/${c.id}`} className="card course-card">
              <div className="code">{c.code}</div><h2>{c.name}</h2>
              <p className="muted">{c.semester} · {c.owner}</p>
              <div className="row" style={{ marginTop: 8 }}>{c.is_staff && c.join_code && <Badge tone="brand">Join code {c.join_code}</Badge>}{c.archived && <Badge>archived</Badge>}</div>
            </Link>
          ))}
        </div>
        <Card title="Create a course">
          <form onSubmit={create}>
            <Field label="Course name"><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} required /></Field>
            <Field label="Code"><input value={f.code} onChange={e => setF({ ...f, code: e.target.value })} required placeholder="CSE111" /></Field>
            <Field label="Semester"><input value={f.semester} onChange={e => setF({ ...f, semester: e.target.value })} required /></Field>
            <button className="btn">Create course</button>
          </form>
        </Card>
      </div>
    </Page>
  )
}

export function CourseManage() {
  const { id } = useParams()
  const [tab, setTab] = useState('assignments')
  const [course, loadCourse] = useApi(`/api/courses/${id}`)
  const [msg, setMsg, run] = useMsg()
  if (!course) return <Loading />
  return (
    <Page title={`${course.code} ${course.name}`} subtitle={`${course.semester} · join code ${course.join_code}`} back={['/staff', 'My courses']}
      actions={course.archived ? <Badge>archived (read-only)</Badge> : null}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <Tabs value={tab} onChange={setTab} tabs={[['assignments', 'Assignments'], ['people', 'Students & TAs'], ['news', 'Announcements'], ['heatmap', 'Class heatmap'], ['settings', 'Settings']]} />
      {tab === 'assignments' && <CourseAssignments course={course} run={run} />}
      {tab === 'people' && <CoursePeople course={course} run={run} />}
      {tab === 'news' && <CourseNews course={course} run={run} />}
      {tab === 'heatmap' && <Heatmap courseId={course.id} />}
      {tab === 'settings' && <CourseSettings course={course} run={run} reload={loadCourse} />}
    </Page>
  )
}

function CourseAssignments({ course, run }) {
  const nav = useNavigate()
  const [list] = useApi(`/api/courses/${course.id}/assignments`)
  const [langs] = useApi('/api/languages')
  const [f, setF] = useState({ title: '', language: 'python', deadline: toLocalInput() })
  const create = e => {
    e.preventDefault()
    run(() => api.post(`/api/courses/${course.id}/assignments`, { ...f, deadline: new Date(f.deadline).toISOString() }).then(a => nav(`/staff/assignments/${a.id}`)), 'Created.')
  }
  return (
    <div className="grid side">
      <Card title="Assignments">
        {!list ? <Loading /> : !list.length ? <Empty>No assignments yet.</Empty> : (
          <table><thead><tr><th>Title</th><th>Status</th><th>Language</th><th>Deadline</th><th>Submissions</th><th></th></tr></thead>
            <tbody>{list.map(a => (
              <tr key={a.id}><td><Link to={`/staff/assignments/${a.id}`}><b>{a.title}</b></Link></td>
                <td><Badge tone={a.status === 'published' ? 'ok' : 'info'}>{a.status}</Badge></td><td>{a.language}</td>
                <td>{fmtDate(a.deadline)}</td><td>{a.submission_count}</td>
                <td className="row"><Link to={`/staff/assignments/${a.id}/submissions`}>Review</Link><Link to={`/staff/assignments/${a.id}/similarity`}>Similarity</Link></td></tr>))}</tbody></table>
        )}
      </Card>
      <Card title="New assignment">
        <form onSubmit={create}>
          <Field label="Title"><input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} required /></Field>
          <Field label="Language"><select value={f.language} onChange={e => setF({ ...f, language: e.target.value })}>
            {langs?.filter(l => l.enabled).map(l => <option key={l.key} value={l.key}>{l.name}</option>)}</select></Field>
          <Field label="Deadline"><input type="datetime-local" value={f.deadline} onChange={e => setF({ ...f, deadline: e.target.value })} required /></Field>
          <button className="btn" disabled={course.archived}>Create as draft</button>
        </form>
      </Card>
    </div>
  )
}

function CoursePeople({ course, run }) {
  const [members, load] = useApi(`/api/courses/${course.id}/members`)
  const [ta, setTa] = useState('')
  const roster = async e => {
    const file = e.target.files[0]; if (!file) return
    const form = new FormData(); form.append('file', file)
    await run(() => api.upload(`/api/courses/${course.id}/roster`, form), r => `Enrolled ${r.enrolled} students (${r.accounts_created} new accounts, each sent an e-mail).`)
    e.target.value = ''; load()
  }
  return (
    <div className="grid side">
      <Card title={`Members (${members?.length ?? 0})`}>
        {!members ? <Loading /> : (
          <table><thead><tr><th>Name</th><th>E-mail</th><th>Role</th><th></th></tr></thead>
            <tbody>{members.map(mb => (
              <tr key={mb.user_id}><td>{mb.name}</td><td>{mb.email}</td><td><Badge tone={mb.role === 'ta' ? 'brand' : 'info'}>{mb.role}</Badge></td>
                <td><button className="btn ghost small" onClick={() => run(() => api.del(`/api/courses/${course.id}/members/${mb.user_id}`).then(load), 'Removed.')}>Remove</button></td></tr>))}</tbody></table>
        )}
      </Card>
      <div>
        <Card title="Enroll students">
          <p>Students can join with the code <Badge tone="brand">{course.join_code}</Badge></p>
          <p className="muted">Or upload a CSV roster with columns <code>email,name</code>.</p>
          <label className="btn ghost" style={{ display: 'inline-block', marginTop: 8 }}>Upload CSV roster<input type="file" accept=".csv,text/csv" hidden onChange={roster} /></label>
        </Card>
        <Card title="Add a TA">
          <Field label="TA e-mail" hint="The TA needs an Instructor / TA account."><input value={ta} onChange={e => setTa(e.target.value)} placeholder="ta.nour@aiu.edu.eg" /></Field>
          <button className="btn" onClick={() => run(() => api.post(`/api/courses/${course.id}/tas`, { email: ta }).then(() => { setTa(''); load() }), 'TA added.')}>Add TA</button>
        </Card>
      </div>
    </div>
  )
}

function CourseNews({ course, run }) {
  const [news, load] = useApi(`/api/courses/${course.id}/announcements`)
  const [f, setF] = useState({ title: '', body: '' })
  return (
    <div className="grid side">
      <Card title="Announcements">
        {!news?.length ? <Empty>No announcements yet.</Empty> : news.map(n => (
          <div key={n.id} className="list-item" style={{ display: 'block' }}><b>{n.title}</b><div className="statement">{n.body}</div><small className="muted">{n.author} · {fmtDate(n.created_at)}</small></div>))}
      </Card>
      <Card title="Post an announcement">
        <Field label="Title"><input value={f.title} onChange={e => setF({ ...f, title: e.target.value })} /></Field>
        <Field label="Message"><textarea rows={5} value={f.body} onChange={e => setF({ ...f, body: e.target.value })} /></Field>
        <button className="btn" disabled={!f.title || !f.body} onClick={() => run(() => api.post(`/api/courses/${course.id}/announcements`, f).then(() => { setF({ title: '', body: '' }); load() }), 'Posted. Every student was notified.')}>Post</button>
      </Card>
    </div>
  )
}

export function Heatmap({ courseId }) {
  const [hm] = useApi(`/api/courses/${courseId}/heatmap`)
  if (!hm) return <Loading />
  const max = Math.max(1, ...Object.values(hm.cells))
  const color = v => v === 0 ? '#f7f8fb' : `rgba(196, 50, 28, ${0.12 + 0.75 * v / max})`
  return (
    <Card title="Which concepts does the class struggle with?" actions={<small className="muted">Number of students tagged with each misconception per assignment</small>}>
      <div className="table-wrap"><table className="heat">
        <thead><tr><th>Misconception</th>{hm.assignments.map(a => <th key={a.id}>{a.title}<div><small>{a.students} students</small></div></th>)}</tr></thead>
        <tbody>{hm.categories.map(c => (
          <tr key={c.key}><td>{c.name}</td>{hm.assignments.map(a => {
            const v = hm.cells[`${c.key}:${a.id}`] || 0
            return <td key={a.id} className="cell" style={{ background: color(v), color: v / max > 0.6 ? '#fff' : undefined }}>{v || ''}</td>
          })}</tr>))}</tbody>
      </table></div>
    </Card>
  )
}

function CourseSettings({ course, run, reload }) {
  const [f, setF] = useState({ name: course.name, code: course.code, semester: course.semester })
  return (
    <div className="grid two">
      <Card title="Course details">
        <Field label="Name"><input value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Code"><input value={f.code} onChange={e => setF({ ...f, code: e.target.value })} /></Field>
        <Field label="Semester"><input value={f.semester} onChange={e => setF({ ...f, semester: e.target.value })} /></Field>
        <button className="btn" onClick={() => run(() => api.put(`/api/courses/${course.id}`, f).then(reload), 'Saved.')}>Save</button>
      </Card>
      <Card title="Archive">
        <p className="muted">An archived course keeps all its data, but it becomes read-only: no new submissions, assignments or announcements.</p>
        <button className={'btn ' + (course.archived ? '' : 'danger')} style={{ marginTop: 10 }}
          onClick={() => run(() => api.put(`/api/courses/${course.id}`, { archived: !course.archived }).then(reload), course.archived ? 'Course restored.' : 'Course archived.')}>
          {course.archived ? 'Restore course' : 'Archive course'}</button>
      </Card>
    </div>
  )
}

export function AssignmentEditor() {
  const { id } = useParams()
  const nav = useNavigate()
  const [a, load] = useApi(`/api/assignments/${id}`)
  const [tab, setTab] = useState('details')
  const [msg, setMsg, run] = useMsg()
  if (!a) return <Loading />
  return (
    <Page title={a.title} subtitle={`${a.course} · ${a.language} · due ${fmtDate(a.deadline)}`} back={[`/staff/courses/${a.course_id}`, a.course]}
      actions={<>
        <Badge tone={a.status === 'published' ? 'ok' : 'info'}>{a.status}</Badge>
        <Link className="btn ghost" to={`/staff/assignments/${a.id}/submissions`}>Submissions</Link>
        <Link className="btn ghost" to={`/staff/assignments/${a.id}/similarity`}>Similarity</Link>
        {a.status === 'draft'
          ? <button className="btn" onClick={() => run(() => api.post(`/api/assignments/${a.id}/publish`).then(load), 'Published. Students were notified.')}>Publish</button>
          : <button className="btn ghost" onClick={() => run(() => api.post(`/api/assignments/${a.id}/unpublish`).then(load), 'Moved back to draft.')}>Unpublish</button>}
      </>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <Tabs value={tab} onChange={setTab} tabs={[['details', 'Details'], ['tests', `Test cases (${a.tests.length})`], ['reference', 'Reference solution'], ['grading', 'Grading policy'], ['categories', 'Misconceptions']]} />
      {tab === 'details' && <AssignmentDetails a={a} run={run} load={load} onDelete={() => run(() => api.del(`/api/assignments/${a.id}`).then(() => nav(`/staff/courses/${a.course_id}`)), 'Deleted.')} />}
      {tab === 'tests' && <TestsTab a={a} run={run} load={load} />}
      {tab === 'reference' && <ReferenceTab a={a} run={run} load={load} />}
      {tab === 'grading' && <GradingTab a={a} run={run} load={load} />}
      {tab === 'categories' && <CategoriesTab a={a} run={run} load={load} />}
    </Page>
  )
}

function AssignmentDetails({ a, run, load, onDelete }) {
  const [f, setF] = useState({ title: a.title, statement: a.statement, deadline: toLocalInput(a.deadline), time_limit_ms: a.time_limit_ms, memory_mb: a.memory_mb, max_submissions: a.max_submissions, late_allowed: a.late_allowed, starter_code: a.starter_code, language: a.language })
  const [langs] = useApi('/api/languages')
  const set = k => e => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const save = () => run(() => api.put(`/api/assignments/${a.id}`, { ...f, deadline: new Date(f.deadline).toISOString(), time_limit_ms: +f.time_limit_ms, memory_mb: +f.memory_mb, max_submissions: +f.max_submissions }).then(load),
    a.status === 'published' ? 'Saved. Students were notified of the change.' : 'Saved.')
  return (
    <div className="grid two">
      <Card title="Assignment">
        <Field label="Title"><input value={f.title} onChange={set('title')} /></Field>
        <Field label="Statement"><textarea rows={10} value={f.statement} onChange={set('statement')} /></Field>
        <div className="row">
          <Field label="Language"><select value={f.language} onChange={set('language')}>{langs?.filter(l => l.enabled).map(l => <option key={l.key} value={l.key}>{l.name}</option>)}</select></Field>
          <Field label="Deadline"><input type="datetime-local" value={f.deadline} onChange={set('deadline')} /></Field>
        </div>
        <div className="row">
          <Field label="Time limit (ms)"><input type="number" value={f.time_limit_ms} onChange={set('time_limit_ms')} /></Field>
          <Field label="Memory (MB)"><input type="number" value={f.memory_mb} onChange={set('memory_mb')} /></Field>
          <Field label="Max submissions"><input type="number" value={f.max_submissions} onChange={set('max_submissions')} /></Field>
        </div>
        <label className="check"><input type="checkbox" checked={f.late_allowed} onChange={set('late_allowed')} /> Accept late submissions (with the late penalty)</label>
        <div className="row" style={{ marginTop: 10 }}><button className="btn" onClick={save}>Save changes</button><button className="btn danger" onClick={onDelete}>Delete</button></div>
      </Card>
      <Card title="Starter code" actions={<small className="muted">Shown to students and ignored by similarity checks</small>}>
        <CodeEditor value={f.starter_code} onChange={v => setF({ ...f, starter_code: v })} rows={18} />
        <button className="btn" style={{ marginTop: 10 }} onClick={save}>Save</button>
      </Card>
    </div>
  )
}

function TestsTab({ a, run, load }) {
  const [f, setF] = useState({ input: '', expected_output: '', hidden: false, weight: 1 })
  const [zipHidden, setZipHidden] = useState(true)
  const zip = async e => {
    const file = e.target.files[0]; if (!file) return
    const form = new FormData(); form.append('file', file); form.append('hidden', zipHidden)
    await run(() => api.upload(`/api/assignments/${a.id}/tests/zip`, form), r => `Added ${r.added} tests from the ZIP.`); e.target.value = ''; load()
  }
  return (
    <div className="grid side">
      <Card title="Test cases">
        {!a.tests.length ? <Empty>No tests yet.</Empty> : (
          <table><thead><tr><th>#</th><th>Input</th><th>Expected output</th><th>Visibility</th><th>Weight</th><th></th></tr></thead>
            <tbody>{a.tests.map((t, i) => (
              <tr key={t.id}><td>{i + 1}{t.suspect && <div><Badge tone="bad" >suspect</Badge><div><small className="muted">{t.suspect_reason}</small></div></div>}</td>
                <td><pre className="out">{t.input}</pre></td><td><pre className="out">{t.expected_output || '(not generated)'}</pre></td>
                <td><button className="btn ghost small" onClick={() => run(() => api.put(`/api/tests/${t.id}`, { hidden: !t.hidden }).then(load), 'Updated.')}>{t.hidden ? 'Hidden' : 'Public'}</button></td>
                <td><input type="number" step="0.5" min="0" defaultValue={t.weight} style={{ width: 70 }} onBlur={e => +e.target.value !== t.weight && run(() => api.put(`/api/tests/${t.id}`, { weight: +e.target.value }).then(load), 'Weight saved.')} /></td>
                <td><button className="btn ghost small" onClick={() => run(() => api.del(`/api/tests/${t.id}`).then(load), 'Deleted.')}>Delete</button></td></tr>))}</tbody></table>
        )}
      </Card>
      <div>
        <Card title="Add a test">
          <Field label="Input"><textarea rows={3} value={f.input} onChange={e => setF({ ...f, input: e.target.value })} style={{ fontFamily: 'var(--mono)' }} /></Field>
          <Field label="Expected output" hint="Leave empty to generate it from the reference solution."><textarea rows={3} value={f.expected_output} onChange={e => setF({ ...f, expected_output: e.target.value })} style={{ fontFamily: 'var(--mono)' }} /></Field>
          <div className="row">
            <Field label="Weight"><input type="number" step="0.5" value={f.weight} onChange={e => setF({ ...f, weight: +e.target.value })} /></Field>
            <label className="check"><input type="checkbox" checked={f.hidden} onChange={e => setF({ ...f, hidden: e.target.checked })} /> Hidden</label>
          </div>
          <button className="btn" onClick={() => run(() => api.post(`/api/assignments/${a.id}/tests`, f).then(() => { setF({ ...f, input: '', expected_output: '' }); load() }), 'Test added.')}>Add test</button>
        </Card>
        <Card title="Bulk upload">
          <p className="muted">A ZIP with pairs like <code>1.in</code> / <code>1.out</code>.</p>
          <label className="check"><input type="checkbox" checked={zipHidden} onChange={e => setZipHidden(e.target.checked)} /> Add as hidden tests</label>
          <label className="btn ghost" style={{ display: 'inline-block' }}>Upload ZIP<input type="file" accept=".zip" hidden onChange={zip} /></label>
        </Card>
      </div>
    </div>
  )
}

function ReferenceTab({ a, run, load }) {
  const [code, setCode] = useState(a.reference_code)
  return (
    <div className="grid side">
      <Card title="Reference solution">
        <CodeEditor value={code} onChange={setCode} rows={20} />
        <div className="row" style={{ marginTop: 10 }}>
          <button className="btn ghost" onClick={() => run(() => api.put(`/api/assignments/${a.id}/reference`, { code }).then(load), 'Reference solution saved.')}>Save</button>
          <button className="btn" onClick={() => run(() => api.put(`/api/assignments/${a.id}/reference`, { code }).then(() => api.post(`/api/assignments/${a.id}/reference/generate`)).then(r => { load(); return r }),
            r => `Expected outputs stored for ${r.stored} tests; ${r.flagged} tests flagged as suspect.`)}>Save & generate expected outputs</button>
        </div>
      </Card>
      <Card title="How it is used">
        <p>CodeLens runs the reference solution on every test in the sandbox and stores its output as the expected output.</p>
        <p className="muted">A test on which the reference solution crashes or times out is flagged as suspect, so you can fix it before students see it. Hints that would reveal a line of this solution are withheld automatically.</p>
      </Card>
    </div>
  )
}

function GradingTab({ a, run, load }) {
  const [pct, setPct] = useState(a.late_penalty_pct)
  const total = a.tests.reduce((s, t) => s + t.weight, 0)
  return (
    <div className="grid two">
      <Card title="Score">
        <p>The score is the weighted share of accepted tests, out of 100. Total weight: <b>{total}</b>.</p>
        <table><tbody>{a.tests.map((t, i) => <tr key={t.id}><td>Test {i + 1} {t.hidden && <Badge>hidden</Badge>}</td><td>{t.weight}</td><td>{total ? ((100 * t.weight) / total).toFixed(1) : 0}%</td></tr>)}</tbody></table>
      </Card>
      <div>
        <Card title="Late penalty">
          <Field label="Percent per day late"><input type="number" min="0" max="100" value={pct} onChange={e => setPct(e.target.value)} /></Field>
          {!a.late_allowed && <p className="muted">Late submissions are currently not accepted (see Details).</p>}
          <button className="btn" onClick={() => run(() => api.put(`/api/assignments/${a.id}/policy`, { late_penalty_pct: +pct }).then(load), 'Saved.')}>Save</button>
        </Card>
        <Card title="Re-grade & export">
          <p className="muted">After you change tests or weights, re-grade every submission of this assignment.</p>
          <div className="row" style={{ marginTop: 10 }}>
            <button className="btn" onClick={() => run(() => api.post(`/api/assignments/${a.id}/regrade`), r => `${r.queued} submissions queued for re-grading.`)}>Re-grade all</button>
            <button className="btn ghost" onClick={() => api.download(`/api/assignments/${a.id}/grades.csv`, `grades-${a.id}.csv`)}>Export grades CSV</button>
          </div>
        </Card>
      </div>
    </div>
  )
}

function CategoriesTab({ a, run, load }) {
  const [cats] = useApi('/api/catalog')
  const [sel, setSel] = useState(a.categories || [])
  if (!cats) return <Loading />
  const all = sel.length === 0
  const toggle = k => setSel(all ? cats.filter(c => c.key !== k).map(c => c.key) : sel.includes(k) ? sel.filter(x => x !== k) : [...sel, k])
  return (
    <Card title="Misconception categories used for this assignment" actions={<small className="muted">{all ? 'All categories apply' : `${sel.length} selected`}</small>}>
      <div className="grid two">{cats.filter(c => c.enabled).map(c => (
        <label key={c.key} className="check"><input type="checkbox" checked={all || sel.includes(c.key)} onChange={() => toggle(c.key)} /> <b>{c.name}</b></label>))}</div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="btn" onClick={() => run(() => api.put(`/api/assignments/${a.id}`, { categories: sel }).then(load), 'Saved.')}>Save</button>
        <button className="btn ghost" onClick={() => setSel([])}>Use all</button>
      </div>
    </Card>
  )
}

export function SubmissionsReview() {
  const { id } = useParams()
  const nav = useNavigate()
  const [a] = useApi(`/api/assignments/${id}`)
  const [filter, setFilter] = useState({ verdict: '', student: '', only_final: false })
  const q = new URLSearchParams({ verdict: filter.verdict, student: filter.student, only_final: filter.only_final }).toString()
  const [subs] = useApi(`/api/assignments/${id}/submissions?${q}`)
  return (
    <Page title="Submissions" subtitle={a ? `${a.title} · ${a.course}` : ''} back={[`/staff/assignments/${id}`, 'Assignment']}
      actions={<button className="btn ghost" onClick={() => api.download(`/api/assignments/${id}/grades.csv`, `grades-${id}.csv`)}>Export grades CSV</button>}>
      <Card>
        <div className="row">
          <Field label="Student"><input value={filter.student} onChange={e => setFilter({ ...filter, student: e.target.value })} placeholder="name or e-mail" /></Field>
          <Field label="Verdict"><select value={filter.verdict} onChange={e => setFilter({ ...filter, verdict: e.target.value })}>
            <option value="">All</option>{['Accepted', 'Wrong Answer', 'Runtime Error', 'Time Limit', 'Memory Limit', 'Compile Error'].map(v => <option key={v}>{v}</option>)}</select></Field>
          <label className="check"><input type="checkbox" checked={filter.only_final} onChange={e => setFilter({ ...filter, only_final: e.target.checked })} /> Latest per student only</label>
        </div>
        {!subs ? <Loading /> : !subs.length ? <Empty>No submissions match.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>#</th><th>Student</th><th>Verdict</th><th>Score</th><th>Misconceptions</th><th>Submitted</th></tr></thead>
            <tbody>{subs.map(s => (
              <tr key={s.id} className="click" onClick={() => nav(`/submissions/${s.id}`)}>
                <td>#{s.id}</td><td>{s.student.name}<div><small className="muted">{s.student.email}</small></div></td>
                <td><Verdict v={s.verdict} status={s.status} /></td><td><Score value={s.final_score} />{s.overridden && <Badge tone="brand">override</Badge>}</td>
                <td>{s.tags.filter(t => t !== 'unclassified').map(t => <Badge key={t} tone="warn">{t.replaceAll('_', ' ')}</Badge>)}</td>
                <td><small>{fmtDate(s.created_at)}</small>{s.late_days > 0 && <Badge tone="warn">late {s.late_days}d</Badge>}</td></tr>))}</tbody>
          </table></div>
        )}
      </Card>
    </Page>
  )
}

export function ReReviews() {
  const [status, setStatus] = useState('open')
  const [rows, load] = useApi(`/api/rereviews?status=${status}`)
  const [answer, setAnswer] = useState(null)
  const [msg, setMsg, run] = useMsg()
  return (
    <Page title="Re-review requests" subtitle="Students who asked for their grade to be checked."
      actions={<select value={status} onChange={e => setStatus(e.target.value)} style={{ width: 160 }}><option value="open">Open</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option><option value="">All</option></select>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <Card>
        {!rows ? <Loading /> : !rows.length ? <Empty>No requests.</Empty> : (
          <table><thead><tr><th>Student</th><th>Assignment</th><th>Reason</th><th>Score</th><th>Status</th><th></th></tr></thead>
            <tbody>{rows.map(r => (
              <tr key={r.id}><td>{r.student}<div><small className="muted">{r.email}</small></div></td><td><Link to={`/submissions/${r.submission_id}`}>{r.assignment} #{r.submission_id}</Link></td>
                <td>{r.reason}{r.reply && <div><small><b>Reply:</b> {r.reply}</small></div>}</td><td><Score value={r.score} /></td>
                <td><Badge tone={r.status === 'accepted' ? 'ok' : r.status === 'rejected' ? 'bad' : 'info'}>{r.status}</Badge></td>
                <td>{r.status === 'open' && <button className="btn small" onClick={() => setAnswer({ ...r, reply: '', new_score: r.score ?? '' })}>Answer</button>}</td></tr>))}</tbody></table>
        )}
      </Card>
      {answer && (
        <Modal title={`Answer ${answer.student}`} onClose={() => setAnswer(null)}>
          <p className="muted">“{answer.reason}”</p>
          <Field label="Reply"><textarea rows={3} value={answer.reply} onChange={e => setAnswer({ ...answer, reply: e.target.value })} /></Field>
          <Field label="New score if accepted" hint="Leave as is to keep the score."><input type="number" value={answer.new_score} onChange={e => setAnswer({ ...answer, new_score: e.target.value })} /></Field>
          <div className="row">
            <button className="btn" onClick={() => run(() => api.put(`/api/rereviews/${answer.id}`, { status: 'accepted', reply: answer.reply, new_score: answer.new_score === '' || +answer.new_score === answer.score ? null : +answer.new_score }).then(() => { setAnswer(null); load() }), 'Accepted. The student was notified.')}>Accept</button>
            <button className="btn danger" onClick={() => run(() => api.put(`/api/rereviews/${answer.id}`, { status: 'rejected', reply: answer.reply }).then(() => { setAnswer(null); load() }), 'Rejected. The student was notified.')}>Reject</button>
          </div>
        </Modal>
      )}
    </Page>
  )
}

export function SimilarityPage() {
  const { id } = useParams()
  const nav = useNavigate()
  const [a] = useApi(`/api/assignments/${id}`)
  const [threshold, setThreshold] = useState(30)
  const [data, load] = useApi(`/api/assignments/${id}/similarity?threshold=${threshold}`)
  const [msg, setMsg, run] = useMsg()
  useEffect(() => {
    if (data?.run?.status === 'running') { const t = setTimeout(load, 1000); return () => clearTimeout(t) }
  }, [data, load])
  return (
    <Page title="Similarity report" subtitle={a ? `${a.title} · pairs are flagged for review, never accused` : ''} back={[`/staff/assignments/${id}`, 'Assignment']}
      actions={<>
        <button className="btn ghost" onClick={() => api.download(`/api/assignments/${id}/similarity/export.csv?threshold=${threshold}`, `similarity-${id}.csv`)}>Export CSV</button>
        <button className="btn ghost" onClick={() => api.download(`/api/assignments/${id}/similarity/export.pdf?threshold=${threshold}`, `similarity-${id}.pdf`)}>Export PDF</button>
        <button className="btn" onClick={() => run(() => api.post(`/api/assignments/${id}/similarity/run`).then(load), 'Comparison started in the background.')}>Run comparison</button>
      </>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <Card>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <div>{data?.run ? <>Last run {fmtDate(data.run.created_at)} · <Badge tone={data.run.status === 'done' ? 'ok' : 'info'}>{data.run.status}</Badge> · {data.run.pairs_compared} pairs compared</> : <span className="muted">No comparison yet. Click “Run comparison”.</span>}</div>
          <label className="row">Threshold <input type="range" min="0" max="100" value={threshold} onChange={e => setThreshold(+e.target.value)} style={{ width: 160 }} /> <b>{threshold}</b></label>
        </div>
      </Card>
      <Card title="Suspicious pairs (highest first)">
        {!data ? <Loading /> : !data.pairs.length ? <Empty>No pairs above the threshold.</Empty> : (
          <table><thead><tr><th>Score</th><th>Student A</th><th>Student B</th><th>Status</th><th>Note</th></tr></thead>
            <tbody>{data.pairs.map(p => (
              <tr key={p.id} className="click" onClick={() => nav(`/staff/similarity/${p.id}`)}>
                <td><div className="row"><div className="bar" style={{ width: p.score, background: p.score > 70 ? 'var(--bad)' : 'var(--warn)' }} /><b>{p.score}</b></div></td>
                <td>{p.a.student}</td><td>{p.b.student}</td>
                <td><Badge tone={{ escalated: 'bad', dismissed: 'info', reviewed: 'ok' }[p.status] || 'warn'}>{p.status}</Badge></td><td><small>{p.note}</small></td></tr>))}</tbody></table>
        )}
      </Card>
    </Page>
  )
}

export function PairView() {
  const { id } = useParams()
  const [p, load] = useApi(`/api/similarity/pairs/${id}`)
  const [note, setNote] = useState(null)
  const [msg, setMsg, run] = useMsg()
  if (!p) return <Loading />
  const la = new Set(), lb = new Set()
  p.matches.forEach(([a1, a2, b1, b2]) => { for (let i = a1; i <= a2; i++) la.add(i); for (let i = b1; i <= b2; i++) lb.add(i) })
  const n = note ?? p.note
  const flag = status => run(() => api.put(`/api/similarity/pairs/${p.id}`, { status, note: n }).then(load), `Marked ${status}.`)
  return (
    <Page title={`Pair #${p.id} · similarity ${p.score}`} back={[`/staff/assignments/${p.assignment_id}/similarity`, 'Similarity report']}
      actions={<Badge tone={{ escalated: 'bad', dismissed: 'info', reviewed: 'ok' }[p.status] || 'warn'}>{p.status}</Badge>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid two">
        <Card title={`${p.a.student} · #${p.a.submission_id}`} actions={<Link to={`/submissions/${p.a.submission_id}`}>Open</Link>}><CodeView code={p.a.code} highlight={la} /></Card>
        <Card title={`${p.b.student} · #${p.b.submission_id}`} actions={<Link to={`/submissions/${p.b.submission_id}`}>Open</Link>}><CodeView code={p.b.code} highlight={lb} /></Card>
      </div>
      <Card title="Decision">
        <p className="muted">Highlighted lines match after variable names and literals are normalized.</p>
        <Field label="Note" hint="Required to escalate."><textarea rows={2} value={n} onChange={e => setNote(e.target.value)} /></Field>
        <div className="row">
          <button className="btn ghost" onClick={() => flag('reviewed')}>Mark reviewed</button>
          <button className="btn ghost" onClick={() => flag('dismissed')}>Dismiss</button>
          <button className="btn danger" onClick={() => flag('escalated')}>Escalate</button>
        </div>
      </Card>
    </Page>
  )
}

export function Catalog() {
  const [cats, load] = useApi('/api/catalog')
  const [acc] = useApi('/api/catalog/accuracy')
  const [edit, setEdit] = useState(null)
  const [msg, setMsg, run] = useMsg()
  const save = () => run(() => (edit.id ? api.put(`/api/catalog/${edit.id}`, edit) : api.post('/api/catalog', edit)).then(() => { setEdit(null); load() }), 'Saved.')
  return (
    <Page title="Misconception catalog" subtitle="The categories CodeLens uses to explain failures."
      actions={<button className="btn" onClick={() => setEdit({ name: '', explanation: '', hint: '', enabled: true, threshold: 0.5 })}>Add category</button>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid three" style={{ marginBottom: 18 }}>
        <div className="stat"><div className="v">{cats?.filter(c => c.enabled).length ?? '–'}</div><div className="l">Active categories</div></div>
        <div className="stat"><div className="v">{acc?.accuracy != null ? `${acc.accuracy}%` : '–'}</div><div className="l">Agreement with TA labels ({acc?.labelled ?? 0} labelled)</div></div>
        <div className="stat"><div className="v">{cats?.reduce((s, c) => s + c.times_used, 0) ?? '–'}</div><div className="l">Tags given</div></div>
      </div>
      <Card>
        {!cats ? <Loading /> : (
          <table><thead><tr><th>Category</th><th>Explanation</th><th>Threshold</th><th>Used</th><th>Helpful</th><th></th></tr></thead>
            <tbody>{cats.map(c => (
              <tr key={c.id} style={{ opacity: c.enabled ? 1 : 0.5 }}><td><b>{c.name}</b><div><small className="muted">{c.key}</small></div>{!c.enabled && <Badge>disabled</Badge>}</td>
                <td><small>{c.explanation}</small></td><td>{c.threshold}</td><td>{c.times_used}</td><td>{c.helpful_pct != null ? `${c.helpful_pct}%` : '—'}</td>
                <td><button className="btn ghost small" onClick={() => setEdit(c)}>Edit</button></td></tr>))}</tbody></table>
        )}
      </Card>
      {edit && (
        <Modal title={edit.id ? `Edit ${edit.name}` : 'New category'} onClose={() => setEdit(null)}>
          <Field label="Name"><input value={edit.name} onChange={e => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Explanation shown to students"><textarea rows={3} value={edit.explanation} onChange={e => setEdit({ ...edit, explanation: e.target.value })} /></Field>
          <Field label="Guiding hint"><textarea rows={2} value={edit.hint} onChange={e => setEdit({ ...edit, hint: e.target.value })} /></Field>
          <Field label="Detection rule: confidence threshold" hint="A tag is given only when the rule's confidence reaches this value (0-1)."><input type="number" step="0.05" min="0" max="1" value={edit.threshold} onChange={e => setEdit({ ...edit, threshold: +e.target.value })} /></Field>
          <label className="check"><input type="checkbox" checked={edit.enabled} onChange={e => setEdit({ ...edit, enabled: e.target.checked })} /> Enabled</label>
          <button className="btn" onClick={save}>Save</button>
        </Modal>
      )}
    </Page>
  )
}
