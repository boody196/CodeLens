import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, fmtDate } from '../api'
import { useAuth } from '../auth'
import { Alert, Badge, Card, CodeView, Empty, Field, Loading, Page, Score, Verdict, useApi } from '../components'

export function Notifications() {
  const [items, load] = useApi('/api/notifications')
  const nav = useNavigate()
  const open = async n => { await api.put(`/api/notifications/${n.id}/read`); if (n.link) nav(n.link); else load() }
  return (
    <Page title="Notifications" actions={<button className="btn ghost" onClick={async () => { await api.post('/api/notifications/read-all'); load() }}>Mark all as read</button>}>
      <Card>
        {!items ? <Loading /> : !items.length ? <Empty>No notifications yet.</Empty> : items.map(n => (
          <div key={n.id} className={'notice ' + (n.read ? '' : 'unread')}>
            <span className={'dot ' + (n.read ? 'read' : '')} />
            <div style={{ flex: 1 }}>
              <div>{n.message}</div>
              <small className="muted">{fmtDate(n.created_at)} · <Badge tone={n.kind === 'alert' ? 'bad' : 'info'}>{n.kind}</Badge></small>
            </div>
            {n.link && <button className="btn ghost small" onClick={() => open(n)}>Open</button>}
          </div>
        ))}
      </Card>
    </Page>
  )
}

export function Profile() {
  const { user, refresh } = useAuth()
  const [name, setName] = useState(user.name)
  const [pw, setPw] = useState({ current: '', next: '' })
  const [prefs, setPrefs] = useState(user.notify_prefs || {})
  const [msg, setMsg] = useState({})
  const save = async body => {
    try { await api.put('/api/me', body); await refresh(); setMsg({ success: 'Saved.' }); setPw({ current: '', next: '' }) } catch (e) { setMsg({ error: e.message }) }
  }
  const togglePref = k => { const p = { ...prefs, [k]: !prefs[k] }; setPrefs(p); save({ notify_prefs: p }) }
  return (
    <Page title="Profile" subtitle={`${user.email} · ${user.role}`}>
      <Alert {...msg} onClose={() => setMsg({})} />
      <div className="grid two">
        <Card title="Your details">
          <Field label="Name"><input value={name} onChange={e => setName(e.target.value)} /></Field>
          <button className="btn" onClick={() => save({ name })}>Save name</button>
          <h3>Change password</h3>
          <Field label="Current password"><input type="password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} /></Field>
          <Field label="New password" hint="At least 8 characters"><input type="password" value={pw.next} onChange={e => setPw({ ...pw, next: e.target.value })} /></Field>
          <button className="btn" onClick={() => save({ current_password: pw.current, new_password: pw.next })} disabled={!pw.current || !pw.next}>Change password</button>
        </Card>
        <Card title="Notifications I want to receive">
          {[['result', 'A submission result is ready'], ['reminder', 'Deadline reminder 24 hours before'], ['announcement', 'Course announcements and assignment changes'], ['email', 'Also send notifications by e-mail']].map(([k, label]) => (
            <label key={k} className="check"><input type="checkbox" checked={prefs[k] !== false && (k !== 'email' || !!prefs[k])} onChange={() => togglePref(k)} /> {label}</label>
          ))}
        </Card>
      </div>
    </Page>
  )
}

// Submission detail: verdicts per test, misconception feedback, comments, re-review. Used by students and staff.
export function SubmissionPage() {
  const { id } = useParams()
  const [s, load, error] = useApi(`/api/submissions/${id}`)
  const [msg, setMsg] = useState({})
  useEffect(() => {
    if (s && s.status !== 'done' && s.status !== 'failed') {
      const t = setTimeout(load, 1000)
      return () => clearTimeout(t)
    }
  }, [s, load])
  if (error) return <Page title="Submission"><Alert error={error} /></Page>
  if (!s) return <Loading />
  const highlightLines = new Set(s.feedback.flatMap(f => [...(f.hint.matchAll(/line (\d+)/g))].map(mm => +mm[1])))
  const back = s.is_staff ? [`/staff/assignments/${s.assignment_id}/submissions`, 'All submissions'] : [`/assignments/${s.assignment_id}`, s.assignment]
  return (
    <Page title={`Submission #${s.id}`} back={back}
      subtitle={`${s.assignment} · ${s.student?.name} · ${fmtDate(s.created_at)} · ${s.language}`}
      actions={<><Verdict v={s.verdict} status={s.status} /> <span className="score-big">Score <Score value={s.final_score} />/100</span></>}>
      <Alert {...msg} onClose={() => setMsg({})} />
      {s.status !== 'done' && s.status !== 'failed' && (
        <Card><div className="row"><Badge tone="info">{s.status}</Badge>
          {s.status === 'queued' ? `Waiting in the queue${s.queue_position ? ` (position ${s.queue_position})` : ''}…` : 'Running your code in the sandbox…'}</div></Card>
      )}
      {s.status === 'done' && (
        <div className="grid side">
          <div>
            {s.feedback.length > 0 && (
              <Card title="Why did it fail?">
                {s.feedback.map(f => <FeedbackItem key={f.id} f={f} canVote={!s.is_staff} onVoted={load} />)}
              </Card>
            )}
            {s.verdict === 'Accepted' && <Card><div className="row"><Badge tone="ok">All tests passed</Badge> Well done. Every public and hidden test was accepted.</div></Card>}
            {s.compile_output && <Card title="Compiler message"><pre className="out">{s.compile_output}</pre></Card>}
            <Card title="Test results">
              <div className="table-wrap"><table>
                <thead><tr><th>#</th><th>Verdict</th><th>Weight</th><th>Time</th><th>Details</th></tr></thead>
                <tbody>{s.results.map(r => (
                  <tr key={r.n}>
                    <td>{r.n}{r.hidden && <div><Badge>hidden</Badge></div>}</td>
                    <td><Verdict v={r.verdict} />{r.limit_exceeded && <div><small className="muted">{r.limit_exceeded} limit exceeded</small></div>}</td>
                    <td>{r.weight}</td>
                    <td>{r.runtime_ms} ms</td>
                    <td style={{ minWidth: 260 }}>{r.input !== undefined ? (
                      <details><summary>Input / output</summary>
                        <small>Input</small><pre className="out">{r.input}</pre>
                        <small>Expected</small><pre className="out">{r.expected}</pre>
                        <small>Your output</small><pre className="out">{r.stdout || '(empty)'}</pre>
                        {r.stderr && <><small>Error</small><pre className="out">{r.stderr}</pre></>}
                      </details>) : <small className="muted">Hidden test: details are not shown.</small>}</td>
                  </tr>))}</tbody>
              </table></div>
            </Card>
          </div>
          <div>
            <Card title="Grade">
              <p>Tests: <b>{s.raw_score ?? '—'}</b>/100{s.late_days > 0 && <> · late {s.late_days} day(s)</>}</p>
              <p>After late penalty: <b>{s.score ?? '—'}</b></p>
              {s.overridden && <p>Changed by staff to <b>{s.final_score}</b>: <i>{s.override_comment}</i></p>}
            </Card>
            {s.is_staff ? <StaffTools s={s} reload={load} setMsg={setMsg} /> : <ReReview s={s} reload={load} setMsg={setMsg} />}
            <Card title="Comments">
              {!s.comments.length ? <p className="muted">No comments yet.</p> : s.comments.map(c => (
                <div key={c.id} className="list-item" style={{ display: 'block' }}><b>{c.author}</b> <small className="muted">{fmtDate(c.created_at)}</small><div>{c.body}</div></div>
              ))}
            </Card>
          </div>
        </div>
      )}
      <Card title="Code"><CodeView code={s.code} highlight={highlightLines} /></Card>
    </Page>
  )
}

function FeedbackItem({ f, canVote, onVoted }) {
  const vote = async helpful => { await api.post(`/api/tags/${f.id}/vote`, { helpful }); onVoted() }
  return (
    <div className="feedback">
      <h3>{f.name} {f.key !== 'unclassified' && <span className="conf" title={`confidence ${f.confidence}`}><i style={{ width: `${f.confidence * 100}%` }} /></span>}
        {f.key !== 'unclassified' && <small className="muted">{Math.round(f.confidence * 100)}% confidence</small>}</h3>
      <div>{f.explanation}</div>
      <div className="hint"><b>Hint:</b> {f.hint}{f.hint_withheld && <small className="muted"> (a more specific hint was withheld because it was too close to the solution)</small>}</div>
      {canVote ? (
        <div className="row"><small className="muted">Was this helpful?</small>
          <button className={'btn small ' + (f.helpful === true ? '' : 'ghost')} onClick={() => vote(true)}>Yes</button>
          <button className={'btn small ' + (f.helpful === false ? '' : 'ghost')} onClick={() => vote(false)}>No</button></div>
      ) : f.helpful !== null && <small className="muted">Student rated this {f.helpful ? 'helpful' : 'not helpful'}.</small>}
    </div>
  )
}

function ReReview({ s, reload, setMsg }) {
  const [reason, setReason] = useState('')
  const open = s.rereviews.find(r => r.status === 'open')
  const send = async () => {
    try { await api.post(`/api/submissions/${s.id}/rereview`, { reason }); setReason(''); setMsg({ success: 'Re-review requested. Your TA will reply here.' }); reload() } catch (e) { setMsg({ error: e.message }) }
  }
  return (
    <Card title="Re-review">
      {s.rereviews.map(r => (
        <div key={r.id} className="list-item" style={{ display: 'block' }}>
          <Badge tone={r.status === 'accepted' ? 'ok' : r.status === 'rejected' ? 'bad' : 'info'}>{r.status}</Badge> <small className="muted">{fmtDate(r.created_at)}</small>
          <div>{r.reason}</div>{r.reply && <div><b>Reply:</b> {r.reply}</div>}
        </div>
      ))}
      {!open && <>
        <Field label="Ask a TA to check your grade"><textarea rows={3} value={reason} onChange={e => setReason(e.target.value)} placeholder="Explain what you think was graded wrongly" /></Field>
        <button className="btn" onClick={send} disabled={!reason.trim()}>Request re-review</button>
      </>}
    </Card>
  )
}

function StaffTools({ s, reload, setMsg }) {
  const [comment, setComment] = useState('')
  const [ov, setOv] = useState({ score: s.overridden ? s.final_score : '', comment: '' })
  const [cats] = useApi('/api/catalog')
  const run = async (fn, ok) => { try { await fn(); setMsg({ success: ok }); reload() } catch (e) { setMsg({ error: e.message }) } }
  return (
    <>
      <Card title="Comment for the student">
        <textarea rows={3} value={comment} onChange={e => setComment(e.target.value)} />
        <button className="btn" style={{ marginTop: 8 }} disabled={!comment.trim()} onClick={() => run(() => api.post(`/api/submissions/${s.id}/comments`, { body: comment }).then(() => setComment('')), 'Comment added.')}>Add comment</button>
      </Card>
      <Card title="Override grade">
        <div className="row">
          <Field label="New score"><input type="number" min="0" max="100" value={ov.score} onChange={e => setOv({ ...ov, score: e.target.value })} /></Field>
        </div>
        <Field label="Reason (required)"><textarea rows={2} value={ov.comment} onChange={e => setOv({ ...ov, comment: e.target.value })} /></Field>
        <div className="row">
          <button className="btn" onClick={() => run(() => api.post(`/api/submissions/${s.id}/override`, { score: +ov.score, comment: ov.comment }), 'Grade overridden and recorded in the audit log.')}>Override</button>
          {s.overridden && <button className="btn ghost" onClick={() => run(() => api.post(`/api/submissions/${s.id}/override`, { score: null, comment: '' }), 'Override removed.')}>Remove override</button>}
        </div>
      </Card>
      <Card title="TA label (for tagging accuracy)">
        <select value={s.ta_label} onChange={e => run(() => api.put(`/api/submissions/${s.id}/label`, { label: e.target.value }), 'Label saved.')}>
          <option value="">— not labelled —</option>
          <option value="unclassified">Unclassified</option>
          {cats?.map(c => <option key={c.key} value={c.key}>{c.name}</option>)}
        </select>
        <small className="muted">Used to compute how often automatic tags agree with TAs.</small>
      </Card>
      <Card><Link to={`/staff/assignments/${s.assignment_id}/submissions`}>Other submissions of this assignment</Link> · <Link to={`/staff/rereviews`}>Re-review requests</Link></Card>
    </>
  )
}
