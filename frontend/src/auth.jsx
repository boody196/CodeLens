import { createContext, useContext, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'

const AuthCtx = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(!!getToken())

  useEffect(() => {
    if (getToken()) api.get('/api/me').then(setUser).catch(() => setToken(null)).finally(() => setLoading(false))
    const onLogout = () => setUser(null)
    window.addEventListener('codelens-logout', onLogout)
    return () => window.removeEventListener('codelens-logout', onLogout)
  }, [])

  const login = async (email, password) => {
    const r = await api.post('/api/auth/login', { email, password })
    setToken(r.token); setUser(r.user); return r.user
  }
  const register = async (email, name, password) => {
    const r = await api.post('/api/auth/register', { email, name, password })
    setToken(r.token); setUser(r.user); return r.user
  }
  const logout = async () => {
    try { await api.post('/api/auth/logout') } catch { /* already gone */ }
    setToken(null); setUser(null)
  }
  const refresh = async () => setUser(await api.get('/api/me'))

  return <AuthCtx.Provider value={{ user, loading, login, register, logout, refresh }}>{children}</AuthCtx.Provider>
}

export const useAuth = () => useContext(AuthCtx)

export function homeFor(role) {
  return role === 'admin' ? '/admin' : role === 'instructor' ? '/staff' : '/home'
}
