import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errText } from '../api'
import { Alert, Card, Loading, PageTitle, btnDanger, btnGhost, btnPrimary, inputCls } from '../ui'
import type { RosterStudent, SearchStudent } from '../types'

export default function Roster() {
  const [list, setList] = useState<RosterStudent[] | null>(null)
  const [filter, setFilter] = useState('')
  const [sq, setSq] = useState('')
  const [results, setResults] = useState<SearchStudent[]>([])
  const [searched, setSearched] = useState(false)
  const [error, setError] = useState('')
  const [ok, setOk] = useState('')

  const load = useCallback(async () => {
    try { setList(await api<RosterStudent[]>('/api/proctor/students', { query: { q: filter } })); setError('') } catch (e) { setError(errText(e)) }
  }, [filter])
  useEffect(() => { void load() }, [load])

  async function search(ev: FormEvent) {
    ev.preventDefault()
    setError(''); setOk('')
    try { setResults(await api<SearchStudent[]>('/api/proctor/students/search', { query: { q: sq.trim() } })); setSearched(true) } catch (e) { setError(errText(e)) }
  }
  async function add(usn: string) {
    setError(''); setOk('')
    try {
      await api('/api/proctor/students', { json: { usn } })
      setOk(`${usn} added to your students.`)
      setResults((r) => r.map((s) => (s.usn === usn ? { ...s, already_assigned: true } : s)))
      await load()
    } catch (e) { setError(errText(e)) }
  }
  async function remove(usn: string) {
    if (!window.confirm(`Remove ${usn} from your students?`)) return
    setError(''); setOk('')
    try { await api(`/api/proctor/students/${encodeURIComponent(usn)}`, { method: 'DELETE' }); setOk(`${usn} removed.`); await load() } catch (e) { setError(errText(e)) }
  }

  return (
    <>
      <PageTitle>My students</PageTitle>
      {error && <div className="mb-3"><Alert>{error}</Alert></div>}
      {ok && <div className="mb-3"><Alert kind="ok">{ok}</Alert></div>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="font-semibold text-slate-900">Current students</h2>
          <input aria-label="Filter students" placeholder="Filter by USN or name" className={inputCls} value={filter} onChange={(e) => setFilter(e.target.value)} />
          {!list ? <Loading /> : (
            <ul className="mt-3 divide-y divide-slate-100">
              {list.map((s) => (
                <li key={s.usn} className="flex items-center justify-between gap-3 py-2.5 text-sm"><span><span className="font-mono text-xs text-slate-500">{s.usn}</span> <span className="font-medium">{s.name}</span></span><button className={btnDanger} onClick={() => remove(s.usn)}>Remove</button></li>
              ))}
              {!list.length && <li className="py-6 text-center text-sm text-slate-500">No students assigned.</li>}
            </ul>
          )}
        </Card>
        <Card>
          <h2 className="font-semibold text-slate-900">Add a student</h2>
          <form className="mt-2 flex gap-2" onSubmit={search}>
            <input aria-label="Search students" required placeholder="Search USN or name" className={inputCls + ' mt-0'} value={sq} onChange={(e) => setSq(e.target.value)} />
            <button className={btnPrimary}>Search</button>
          </form>
          <ul className="mt-3 divide-y divide-slate-100">
            {results.map((s) => (
              <li key={s.usn} className="flex items-center justify-between gap-3 py-2.5 text-sm"><span><span className="font-mono text-xs text-slate-500">{s.usn}</span> <span className="font-medium">{s.name}</span></span>
                {s.already_assigned ? <span className="text-xs text-slate-500">Already assigned</span> : <button className={btnGhost} onClick={() => add(s.usn)}>Add</button>}</li>
            ))}
            {searched && !results.length && <li className="py-6 text-center text-sm text-slate-500">No matching students.</li>}
          </ul>
        </Card>
      </div>
    </>
  )
}
