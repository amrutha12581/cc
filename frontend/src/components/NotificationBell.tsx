import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell } from 'lucide-react'
import { api, countOf, errText } from '../api'
import { Alert, fmt } from '../ui'
import type { Notif } from '../types'

export default function NotificationBell() {
  const [unread, setUnread] = useState(0)
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<Notif[] | null>(null)
  const [error, setError] = useState('')
  const box = useRef<HTMLDivElement>(null)

  const refreshCount = useCallback(async () => {
    try { setUnread(countOf(await api<Record<string, number>>('/api/notifications/unread-count'))) } catch { /* keep last count */ }
  }, [])

  const loadList = useCallback(async () => {
    try {
      const res = await api<{ items: Notif[]; unread_count: number }>('/api/notifications', { query: { limit: 20 } })
      setItems(res.items)
      setUnread(res.unread_count)
      setError('')
    } catch (e) { setError(errText(e)) }
  }, [])

  useEffect(() => {
    void refreshCount()
    const t = setInterval(() => void refreshCount(), 30000)
    return () => clearInterval(t)
  }, [refreshCount])

  useEffect(() => {
    if (!open) return
    void loadList()
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open, loadList])

  async function openItem(n: Notif) {
    try { if (!n.read_at) await api(`/api/notifications/${n.id}/read`, { method: 'PATCH' }) } catch { /* ignore */ }
    setOpen(false)
    void refreshCount()
    if (n.complaint_id) window.location.hash = `#/complaints/${n.complaint_id}`
  }

  async function readAll() {
    try { await api('/api/notifications/read-all', { method: 'PATCH' }); await loadList() } catch (e) { setError(errText(e)) }
  }

  return (
    <div className="relative" ref={box}>
      <button aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`} className="relative rounded-lg p-2 text-slate-600 hover:bg-slate-100" onClick={() => setOpen(!open)}>
        <Bell size={20} />
        {unread > 0 && <span className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-red-600 px-1 text-[10px] font-bold text-white">{unread > 99 ? '99+' : unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-20 mt-2 w-80 rounded-2xl border border-slate-200 bg-white p-3 shadow-lg">
          <div className="mb-2 flex items-center justify-between"><h2 className="text-sm font-semibold text-slate-900">Notifications</h2><button className="text-xs text-blue-700 hover:underline disabled:opacity-50" disabled={!unread} onClick={readAll}>Mark all read</button></div>
          {error && <Alert>{error}</Alert>}
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
            {items?.map((n) => (
              <li key={n.id}>
                <button className={`block w-full px-2 py-2.5 text-left text-sm hover:bg-slate-50 ${n.read_at ? 'text-slate-500' : 'font-medium text-slate-900'}`} onClick={() => openItem(n)}>
                  <span className="block">{n.message}</span><span className="block text-xs font-normal text-slate-400">{fmt(n.created_at)}</span>
                </button>
              </li>
            ))}
            {items && !items.length && <li className="py-6 text-center text-sm text-slate-500">No notifications.</li>}
            {!items && !error && <li className="py-6 text-center text-sm text-slate-500">Loading...</li>}
          </ul>
        </div>
      )}
    </div>
  )
}
