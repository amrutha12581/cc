import { useEffect, useState } from 'react'
import { api, errText } from '../api'
import { Alert, Card, Loading, PageTitle, btnPrimary, label } from '../ui'
import type { AuthUser } from '../types'

type Summary = Record<string, unknown>
const isNum = (v: unknown): v is number => typeof v === 'number'
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

function Stats({ title, data }: { title: string; data: Record<string, unknown> }) {
  const entries = Object.entries(data).filter(([, v]) => isNum(v)) as [string, number][]
  if (!entries.length) return null
  return (
    <Card>
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {entries.map(([k, v]) => (
          <div key={k} className="rounded-xl bg-slate-50 p-4"><p className="text-3xl font-bold text-blue-900">{v}</p><p className="mt-1 text-xs text-slate-600">{label(k)}</p></div>
        ))}
      </div>
    </Card>
  )
}

export default function Dashboard({ user }: { user: AuthUser }) {
  const [data, setData] = useState<Summary | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api<Summary>('/api/dashboard/summary').then(setData).catch((e) => setError(errText(e))) }, [])

  const top = data ? Object.fromEntries(Object.entries(data).filter(([, v]) => isNum(v))) : {}
  const groups = data ? Object.entries(data).filter(([, v]) => isObj(v)) as [string, Record<string, unknown>][] : []

  return (
    <>
      <PageTitle right={<a href="#/complaints" className={btnPrimary}>View complaints</a>}>Welcome, {user.name}</PageTitle>
      {error && <Alert>{error}</Alert>}
      {!data && !error && <Loading />}
      <div className="space-y-4">
        {data && <Stats title="Overview" data={top} />}
        {groups.map(([k, v]) => <Stats key={k} title={label(k)} data={v} />)}
        {data && !Object.keys(top).length && !groups.length && <Card><p className="text-sm text-slate-600">No complaint activity to show yet.</p></Card>}
      </div>
    </>
  )
}
