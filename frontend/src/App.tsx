import { useCallback, useEffect, useState } from 'react'
import { LogOut, Mail } from 'lucide-react'
import { api, countOf, errText, hasToken, onUnauthorized, setToken } from './api'
import { Alert, Loading, label } from './ui'
import { canFile, type AuthUser } from './types'
import { ChangePassword, Login } from './pages/Login'
import Dashboard from './pages/Dashboard'
import ComplaintList from './pages/ComplaintList'
import NewComplaint from './pages/NewComplaint'
import ComplaintDetail from './pages/ComplaintDetail'
import Roster from './pages/Roster'
import NotificationBell from './components/NotificationBell'

function useHash() {
  const [hash, setHash] = useState(window.location.hash || '#/')
  useEffect(() => {
    const on = () => setHash(window.location.hash || '#/')
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return hash.replace(/^#/, '') || '/'
}

function Nav({ user, path }: { user: AuthUser; path: string }) {
  const links: [string, string][] = [['/', 'Dashboard'], ['/complaints', 'Complaints']]
  if (canFile(user.role)) links.push(['/complaints/new', 'New complaint'])
  if (user.role === 'PROCTOR') links.push(['/students', 'My students'])
  const active = (to: string) => (to === '/' ? path === '/' : to === '/complaints' ? path === '/complaints' || /^\/complaints\/\d+/.test(path) : path === to)
  return (
    <nav className="flex flex-wrap gap-1">
      {links.map(([to, text]) => (
        <a key={to} href={`#${to}`} className={`rounded-lg px-3 py-2 text-sm font-medium ${active(to) ? 'bg-blue-50 text-blue-800' : 'text-slate-600 hover:bg-slate-100'}`}>{text}</a>
      ))}
    </nav>
  )
}

function UnreadMessages() {
  const [n, setN] = useState(0)
  useEffect(() => {
    const load = () => { api<Record<string, number>>('/api/messages/unread-count').then((r) => setN(countOf(r))).catch(() => undefined) }
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])
  return (
    <a href="#/complaints" aria-label={`Unread messages: ${n}`} title="Unread messages" className="relative rounded-lg p-2 text-slate-600 hover:bg-slate-100">
      <Mail size={20} />
      {n > 0 && <span className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-blue-700 px-1 text-[10px] font-bold text-white">{n > 99 ? '99+' : n}</span>}
    </a>
  )
}

function Page({ user, path }: { user: AuthUser; path: string }) {
  const detail = /^\/complaints\/(\d+)$/.exec(path)
  if (path === '/') return <Dashboard user={user} />
  if (path === '/complaints') return <ComplaintList user={user} />
  if (path === '/complaints/new') return canFile(user.role) ? <NewComplaint user={user} /> : <Alert>Your role cannot file complaints.</Alert>
  if (detail) return <ComplaintDetail key={detail[1]} id={Number(detail[1])} user={user} />
  if (path === '/students') return user.role === 'PROCTOR' ? <Roster /> : <Alert>Only Proctors can manage a student roster.</Alert>
  return <Alert>Page not found.</Alert>
}

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [booting, setBooting] = useState(hasToken())
  const [bootError, setBootError] = useState('')
  const path = useHash()

  const signOut = useCallback(() => {
    setToken('')
    setUser(null)
    window.location.hash = '#/'
  }, [])

  useEffect(() => { onUnauthorized(signOut) }, [signOut])

  // Restore a session after a page refresh.
  useEffect(() => {
    if (!hasToken()) return
    api<AuthUser>('/api/auth/me')
      .then(setUser)
      .catch((e) => { setBootError(errText(e)); setToken('') })
      .finally(() => setBooting(false))
  }, [])

  if (booting) return <Loading />
  if (!user) return <><Login onSignedIn={setUser} />{bootError && <div className="mx-auto max-w-md px-5"><Alert>{bootError}</Alert></div>}</>
  if (user.must_change_password) return <ChangePassword onDone={() => setUser({ ...user, must_change_password: false })} onCancel={signOut} />

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-10 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3">
          <a href="#/" className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-blue-700 font-bold text-white">C</span>
            <span className="text-sm font-semibold tracking-wide text-blue-700">CAMPUS CARE</span>
          </a>
          <Nav user={user} path={path} />
          <div className="ml-auto flex items-center gap-1">
            <UnreadMessages />
            <NotificationBell />
            <div className="mx-2 hidden text-right leading-tight sm:block">
              <p className="text-sm font-medium text-slate-900">{user.name}</p>
              <p className="text-xs text-slate-500">{label(user.role)}{user.department ? ` - ${user.department}` : ''}</p>
            </div>
            <button aria-label="Sign out" title="Sign out" className="rounded-lg p-2 text-slate-600 hover:bg-slate-100" onClick={signOut}><LogOut size={20} /></button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8"><Page user={user} path={path} /></main>
    </div>
  )
}
