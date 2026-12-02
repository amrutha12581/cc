import { useState, type FormEvent, type ReactNode } from 'react'
import { api, errText, setToken } from '../api'
import { Alert, Field, btnPrimary, inputCls } from '../ui'
import type { AuthUser, LoginResult } from '../types'

function Shell({ children }: { children: ReactNode }) {
  return (
    <main className="min-h-screen bg-slate-50 px-5 py-8 sm:px-10 sm:py-12">
      <div className="mx-auto max-w-5xl">
        <header className="flex items-center gap-3">
          <div className="grid h-11 w-11 place-items-center rounded-xl bg-blue-700 text-lg font-bold text-white">C</div>
          <div><p className="text-sm font-semibold tracking-wide text-blue-700">CAMPUS CARE</p><p className="text-xs text-slate-500">College complaint management</p></div>
        </header>
        <section className="mt-12 grid overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-sm md:mt-16 md:grid-cols-[1.1fr_.9fr]">
          <div className="bg-blue-950 px-7 py-10 text-white sm:px-10 sm:py-12">
            <p className="text-sm font-semibold uppercase tracking-widest text-blue-200">A clearer way to be heard</p>
            <h1 className="mt-4 max-w-lg text-4xl font-bold leading-tight sm:text-5xl">Your campus concerns, moving in the right direction.</h1>
            <p className="mt-5 max-w-lg leading-7 text-blue-100">Sign in to register a concern and follow its progress with the right college authority.</p>
          </div>
          <div className="px-7 py-9 sm:px-10 sm:py-12">{children}</div>
        </section>
        <p className="mt-5 text-center text-xs text-slate-500">Your login ID is your USN (students) or PNO (staff).</p>
      </div>
    </main>
  )
}

export function Login({ onSignedIn }: { onSignedIn: (user: AuthUser) => void }) {
  const [loginId, setLoginId] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(ev: FormEvent) {
    ev.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await api<LoginResult>('/api/auth/login', { json: { login_id: loginId.trim(), password } })
      setToken(res.access_token)
      onSignedIn(res.user)
    } catch (e) {
      setError(errText(e, 'Sign in failed. Please try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      <h2 className="text-2xl font-bold text-slate-900">Sign in</h2>
      <p className="mt-2 text-sm text-slate-600">Use your student USN or staff PNO.</p>
      <form className="mt-7 space-y-5" onSubmit={submit}>
        <Field name="USN / PNO"><input autoComplete="username" required maxLength={128} className={inputCls} value={loginId} onChange={(e) => setLoginId(e.target.value)} /></Field>
        <Field name="Password"><input type="password" autoComplete="current-password" required maxLength={256} className={inputCls} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {error && <Alert>{error}</Alert>}
        <button className={btnPrimary + ' w-full py-3'} disabled={busy}>{busy ? 'Signing in...' : 'Sign in'}</button>
      </form>
    </Shell>
  )
}

export function ChangePassword({ onDone, onCancel }: { onDone: () => void; onCancel: () => void }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(ev: FormEvent) {
    ev.preventDefault()
    setError('')
    if (next !== confirm) { setError('The new passwords do not match.'); return }
    setBusy(true)
    try {
      await api('/api/auth/change-password', { json: { current_password: current, new_password: next } })
      onDone()
    } catch (e) {
      setError(errText(e, 'Password change failed. Please try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      <h2 className="text-2xl font-bold text-slate-900">Set a new password</h2>
      <p className="mt-2 text-sm leading-6 text-slate-600">Your first-time password must be changed before you can continue.</p>
      <form className="mt-7 space-y-5" onSubmit={submit}>
        <Field name="Current (temporary) password"><input type="password" autoComplete="current-password" required maxLength={256} className={inputCls} value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
        <Field name="New password" hint="At least 8 characters, with a letter and a number."><input type="password" autoComplete="new-password" required minLength={8} maxLength={128} className={inputCls} value={next} onChange={(e) => setNext(e.target.value)} /></Field>
        <Field name="Confirm new password"><input type="password" autoComplete="new-password" required minLength={8} maxLength={128} className={inputCls} value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
        {error && <Alert>{error}</Alert>}
        <button className={btnPrimary + ' w-full py-3'} disabled={busy}>{busy ? 'Saving...' : 'Change password'}</button>
        <button type="button" className="w-full text-sm text-slate-500 hover:text-slate-800" onClick={onCancel}>Sign out</button>
      </form>
    </Shell>
  )
}
