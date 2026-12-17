import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { homeFor, useAuth } from '../auth'
import { Alert, Field, Logo } from '../components'

const DEMO = [
  ['Student', 'sara.student@aiu.edu.eg'],
  ['Instructor', 'dr.hassan@aiu.edu.eg'],
  ['TA', 'ta.nour@aiu.edu.eg'],
  ['Admin', 'admin@aiu.edu.eg'],
]

function AuthShell({ children }) {
  return (
    <div className="auth-wrap">
      <div className="auth-hero">
        <div className="brand" style={{ padding: 0 }}><Logo /> CodeLens</div>
        <h1>Know why your code failed.</h1>
        <p>An automated programming judge for courses. Every failed test comes with the misconception behind it and a hint that never gives the answer away.</p>
        <ul>
          <li>Sandboxed judging for Python and C++</li>
          <li>Misconception tags and a personal weak-spot profile</li>
          <li>Class heatmap and AST-based similarity review for instructors</li>
        </ul>
      </div>
      <div className="auth-form">{children}</div>
    </div>
  )
}

export function Login() {
  const { login, user } = useAuth()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (user) nav(homeFor(user.role)) }, [user, nav])
  const submit = async e => {
    e.preventDefault(); setBusy(true); setError('')
    try { const u = await login(email, password); nav(homeFor(u.role)) } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>Log in</h1>
        <p className="muted" style={{ marginBottom: 18 }}>Use your university e-mail.</p>
        <Alert error={error} />
        <Field label="E-mail"><input type="email" value={email} onChange={e => setEmail(e.target.value)} required autoFocus /></Field>
        <Field label="Password"><input type="password" value={password} onChange={e => setPassword(e.target.value)} required /></Field>
        <button className="btn" style={{ width: '100%' }} disabled={busy}>{busy ? 'Logging in…' : 'Log in'}</button>
        <p style={{ marginTop: 14, display: 'flex', justifyContent: 'space-between' }}>
          <Link to="/forgot-password">Forgot password?</Link><Link to="/register">Create an account</Link>
        </p>
        <div className="demo"><b>Demo accounts</b> (password <code>CodeLens123</code>)
          {DEMO.map(([r, e]) => <button type="button" key={e} onClick={() => { setEmail(e); setPassword('CodeLens123') }}>{r}: {e}</button>)}
        </div>
      </form>
    </AuthShell>
  )
}

export function Register() {
  const { register } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ name: '', email: '', password: '', confirm: '' })
  const [domain, setDomain] = useState('')
  const [error, setError] = useState('')
  useEffect(() => { api.get('/api/public-config').then(c => setDomain(c.email_domain)).catch(() => {}) }, [])
  const submit = async e => {
    e.preventDefault(); setError('')
    if (f.password !== f.confirm) return setError('The passwords do not match.')
    try { await register(f.email, f.name, f.password); nav('/home') } catch (err) { setError(err.message) }
  }
  const set = k => e => setF({ ...f, [k]: e.target.value })
  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>Create a student account</h1>
        <p className="muted" style={{ marginBottom: 18 }}>Instructor and admin accounts are created by the admin.</p>
        <Alert error={error} />
        <Field label="Full name"><input value={f.name} onChange={set('name')} required /></Field>
        <Field label="University e-mail" hint={domain && `Must end with @${domain}`}><input type="email" value={f.email} onChange={set('email')} required /></Field>
        <Field label="Password" hint="At least 8 characters"><input type="password" value={f.password} onChange={set('password')} required /></Field>
        <Field label="Confirm password"><input type="password" value={f.confirm} onChange={set('confirm')} required /></Field>
        <button className="btn" style={{ width: '100%' }}>Create account</button>
        <p style={{ marginTop: 14 }}>Already registered? <Link to="/login">Log in</Link></p>
      </form>
    </AuthShell>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const submit = async e => {
    e.preventDefault()
    try { const r = await api.post('/api/auth/forgot', { email }); setMsg(r.message) } catch (err) { setError(err.message) }
  }
  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>Reset your password</h1>
        <p className="muted" style={{ marginBottom: 18 }}>We will e-mail you a one-time link that works for 1 hour.</p>
        <Alert error={error} success={msg} />
        <Field label="E-mail"><input type="email" value={email} onChange={e => setEmail(e.target.value)} required /></Field>
        <button className="btn" style={{ width: '100%' }}>Send reset link</button>
        <p style={{ marginTop: 14 }}><Link to="/login">Back to log in</Link></p>
      </form>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const [pw, setPw] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(false)
  const submit = async e => {
    e.preventDefault()
    try { await api.post('/api/auth/reset', { token: params.get('token'), password: pw }); setDone(true); setTimeout(() => nav('/login'), 1500) } catch (err) { setError(err.message) }
  }
  return (
    <AuthShell>
      <form onSubmit={submit}>
        <h1>Choose a new password</h1>
        <Alert error={error} success={done && 'Password changed. Redirecting to log in…'} />
        <Field label="New password" hint="At least 8 characters"><input type="password" value={pw} onChange={e => setPw(e.target.value)} required /></Field>
        <button className="btn" style={{ width: '100%' }}>Save password</button>
      </form>
    </AuthShell>
  )
}
