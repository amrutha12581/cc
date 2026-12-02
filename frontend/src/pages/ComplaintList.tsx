import { useCallback, useEffect, useState } from 'react'
import { api, errText } from '../api'
import { Alert, Badge, Card, Loading, PageTitle, btnGhost, btnPrimary, fmt, inputCls, label } from '../ui'
import { canFile, type AuthUser, type Complaint, type ComplaintList as ListT } from '../types'

const STATUSES = ['PENDING', 'IN_PROGRESS', 'RESOLVED']
const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']
const CATEGORIES = ['ACADEMIC', 'STUDENT_RELATED', 'DEPARTMENT', 'INFRASTRUCTURE', 'OTHER']
const PAGE_SIZE = 15

export default function ComplaintList({ user }: { user: AuthUser }) {
  const [f, setF] = useState({ status: '', priority: '', category: '', search: '', date_from: '', date_to: '', withdrawn: false })
  const [page, setPage] = useState(1)
  const [data, setData] = useState<ListT | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const res = await api<ListT>('/api/complaints', { query: { ...f, withdrawn: f.withdrawn ? true : undefined, page, page_size: PAGE_SIZE } })
      setData(res)
      setError('')
    } catch (e) { setError(errText(e)) } finally { setLoading(false) }
  }, [f, page])
  useEffect(() => { void load() }, [load])

  const set = (patch: Partial<typeof f>) => { setPage(1); setF({ ...f, ...patch }) }
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1
  const sel = (key: 'status' | 'priority' | 'category', opts: string[], name: string) => (
    <select aria-label={name} className={inputCls + ' mt-0'} value={f[key]} onChange={(e) => set({ [key]: e.target.value })}>
      <option value="">{name}: all</option>{opts.map((o) => <option key={o} value={o}>{label(o)}</option>)}
    </select>
  )

  return (
    <>
      <PageTitle right={canFile(user.role) ? <a href="#/complaints/new" className={btnPrimary}>New complaint</a> : undefined}>Complaints</PageTitle>
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <input aria-label="Search" placeholder="Search title or description" className={inputCls + ' mt-0'} value={f.search} onChange={(e) => set({ search: e.target.value })} />
          {sel('status', STATUSES, 'Status')}{sel('priority', PRIORITIES, 'Priority')}{sel('category', CATEGORIES, 'Category')}
          <label className="text-xs text-slate-600">From<input type="date" className={inputCls} value={f.date_from} onChange={(e) => set({ date_from: e.target.value })} /></label>
          <label className="text-xs text-slate-600">To<input type="date" className={inputCls} value={f.date_to} onChange={(e) => set({ date_to: e.target.value })} /></label>
          <label className="flex items-center gap-2 text-sm text-slate-700 sm:col-span-2 lg:pt-5"><input type="checkbox" checked={f.withdrawn} onChange={(e) => set({ withdrawn: e.target.checked })} /> Show withdrawn complaints</label>
        </div>
      </Card>
      {error && <Alert>{error}</Alert>}
      {loading && !data ? <Loading /> : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[720px] text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr>{['Code', 'Title', 'Category', 'Status', 'Priority', 'Assigned to', 'Filed'].map((h) => <th key={h} className="px-4 py-3 font-semibold">{h}</th>)}</tr></thead>
            <tbody>
              {data?.items.map((c: Complaint) => (
                <tr key={c.id} className="border-t border-slate-100 hover:bg-slate-50">
                  <td className="px-4 py-3 font-mono text-xs"><a className="text-blue-700 hover:underline" href={`#/complaints/${c.id}`}>{c.complaint_code}</a></td>
                  <td className="max-w-xs px-4 py-3"><a className="font-medium text-slate-900 hover:underline" href={`#/complaints/${c.id}`}>{c.title}</a>{c.mismatch_flag && <span className="ml-2"><Badge value="WARN" text="Category mismatch" /></span>}</td>
                  <td className="px-4 py-3">{label(c.selected_category)}</td>
                  <td className="px-4 py-3">{c.is_withdrawn ? <Badge value="WITHDRAWN" /> : <Badge value={c.status} />}</td>
                  <td className="px-4 py-3"><Badge value={c.current_priority} /></td>
                  <td className="px-4 py-3">{c.assigned_authority_name ?? '-'}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-slate-600">{fmt(c.created_at)}</td>
                </tr>
              ))}
              {data && !data.items.length && <tr><td colSpan={7} className="px-4 py-10 text-center text-slate-500">No complaints found.</td></tr>}
            </tbody>
          </table>
        </Card>
      )}
      {data && data.total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <button className={btnGhost} disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="text-slate-600">Page {page} of {pages}</span>
          <button className={btnGhost} disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
    </>
  )
}
