import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { api, errText } from '../api'
import { Alert, AuthImage, Badge, Card, Field, Loading, btnDanger, btnGhost, btnPrimary, checkImages, fmt, inputCls, label } from '../ui'
import { categoriesFor, type AuthUser, type Category, type Complaint, type HistoryEvent, type Msg, type Priority, type Revision, type Status } from '../types'

type PanelName = 'status' | 'escalate' | 'priority' | 'withdraw' | 'edit' | null

function useSubmit(run: () => Promise<void>, onDone: () => void) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  async function submit(ev: FormEvent) {
    ev.preventDefault()
    setBusy(true); setErr('')
    try { await run(); onDone() } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }
  return { busy, err, submit }
}

function PanelBox({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  return (
    <div className="mt-4 rounded-xl border border-blue-200 bg-blue-50/50 p-4">
      <div className="mb-3 flex items-center justify-between"><h3 className="font-semibold text-slate-900">{title}</h3><button className="text-sm text-slate-500 hover:text-slate-800" onClick={onClose}>Close</button></div>
      {children}
    </div>
  )
}

function StatusForm({ c, done }: { c: Complaint; done: () => void }) {
  const options = (['PENDING', 'IN_PROGRESS', 'RESOLVED'] as Status[]).filter((s) => s !== c.status)
  const [status, setStatus] = useState<Status>(options[0])
  const [note, setNote] = useState('')
  const reopening = c.status === 'RESOLVED'
  const { busy, err, submit } = useSubmit(() => api(`/api/complaints/${c.id}/status`, { method: 'PATCH', json: { status, note: note.trim() || null } }).then(() => undefined), done)
  return (
    <form className="space-y-3" onSubmit={submit}>
      <Field name="New status"><select className={inputCls} value={status} onChange={(e) => setStatus(e.target.value as Status)}>{options.map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></Field>
      <Field name={reopening ? 'Note (required to reopen)' : 'Note (optional)'}><textarea required={reopening} rows={3} className={inputCls} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      {err && <Alert>{err}</Alert>}
      <button className={btnPrimary} disabled={busy}>{busy ? 'Saving...' : 'Update status'}</button>
    </form>
  )
}

function EscalateForm({ c, user, done }: { c: Complaint; user: AuthUser; done: () => void }) {
  const [reason, setReason] = useState('')
  const { busy, err, submit } = useSubmit(() => api(`/api/complaints/${c.id}/escalate`, { json: { reason: reason.trim() } }).then(() => undefined), done)
  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-sm text-slate-600">This reassigns the complaint to the {user.role === 'PROCTOR' ? 'HOD' : 'Principal'} immediately. You keep read-only access.</p>
      <Field name="Reason (required)"><textarea required rows={3} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      {err && <Alert>{err}</Alert>}
      <button className={btnPrimary} disabled={busy}>{busy ? 'Escalating...' : 'Escalate'}</button>
    </form>
  )
}

function PriorityForm({ c, done }: { c: Complaint; done: () => void }) {
  const [priority, setPriority] = useState<Priority>(c.current_priority)
  const [reason, setReason] = useState('')
  const { busy, err, submit } = useSubmit(() => api(`/api/complaints/${c.id}/priority`, { method: 'PATCH', json: { priority, reason: reason.trim() } }).then(() => undefined), done)
  return (
    <form className="space-y-3" onSubmit={submit}>
      <Field name="Priority"><select className={inputCls} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>{(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as Priority[]).map((p) => <option key={p} value={p}>{label(p)}</option>)}</select></Field>
      <Field name="Reason (required)"><textarea required rows={3} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      {err && <Alert>{err}</Alert>}
      <button className={btnPrimary} disabled={busy}>{busy ? 'Saving...' : 'Override priority'}</button>
    </form>
  )
}

function WithdrawForm({ c, done }: { c: Complaint; done: () => void }) {
  const [reason, setReason] = useState('')
  const { busy, err, submit } = useSubmit(() => api(`/api/complaints/${c.id}/withdraw`, { json: { reason: reason.trim() || null } }).then(() => undefined), done)
  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-sm text-slate-600">A withdrawn complaint is closed and cannot be edited or reopened. You would need to file a new one.</p>
      <Field name="Reason (optional)"><textarea rows={3} className={inputCls} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      {err && <Alert>{err}</Alert>}
      <button className={btnDanger} disabled={busy}>{busy ? 'Withdrawing...' : 'Withdraw complaint'}</button>
    </form>
  )
}

function EditForm({ c, done }: { c: Complaint; done: () => void }) {
  const [title, setTitle] = useState(c.title)
  const [description, setDescription] = useState(c.description)
  const [category, setCategory] = useState<Category>(c.selected_category)
  const [remove, setRemove] = useState<number[]>([])
  const [files, setFiles] = useState<File[]>([])
  const [fileErr, setFileErr] = useState('')
  const kept = c.attachments.length - remove.length
  const { busy, err, submit } = useSubmit(async () => {
    const form = new FormData()
    form.set('expected_version', String(c.version))
    form.set('title', title.trim())
    form.set('description', description.trim())
    if (c.status === 'PENDING') form.set('category', category)
    remove.forEach((id) => form.append('remove_attachment_ids', String(id)))
    files.forEach((f) => form.append('add_images', f))
    await api(`/api/complaints/${c.id}`, { method: 'PATCH', form })
  }, done)
  return (
    <form className="space-y-3" onSubmit={submit}>
      <Field name="Title"><input required className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      <Field name="Description"><textarea required rows={5} className={inputCls} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      {c.status === 'PENDING' ? (
        <Field name="Category" hint="Changing the category re-routes the complaint to a different authority."><select className={inputCls} value={category} onChange={(e) => setCategory(e.target.value as Category)}>{categoriesFor(c.complainant_role).map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
      ) : <p className="text-xs text-slate-500">Category can only be changed while the complaint is Pending.</p>}
      {c.attachments.length > 0 && (
        <div><p className="text-sm font-medium text-slate-700">Current images</p><div className="mt-2 flex flex-wrap gap-3">
          {c.attachments.map((a) => (
            <label key={a.id} className="text-xs text-slate-600"><AuthImage url={a.url} name={a.file_name} /><span className="mt-1 flex items-center gap-1"><input type="checkbox" checked={remove.includes(a.id)} onChange={(e) => setRemove(e.target.checked ? [...remove, a.id] : remove.filter((x) => x !== a.id))} /> Remove</span></label>
          ))}</div></div>
      )}
      <Field name="Add images" hint={`You can have up to 3 images in total (${kept} kept).`}>
        <input type="file" multiple accept="image/jpeg,image/png,image/webp" className="mt-1 block w-full text-sm" onChange={(e) => { const p = Array.from(e.target.files ?? []); const problem = checkImages(p, kept); setFileErr(problem); setFiles(problem ? [] : p) }} />
      </Field>
      {(err || fileErr) && <Alert>{err || fileErr}</Alert>}
      <button className={btnPrimary} disabled={busy}>{busy ? 'Saving...' : 'Save changes'}</button>
    </form>
  )
}

function Messages({ c, user, canSend }: { c: Complaint; user: AuthUser; canSend: boolean }) {
  const [items, setItems] = useState<Msg[] | null>(null)
  const [text, setText] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  const load = useCallback(async () => {
    try {
      const res = await api<{ items: Msg[]; unread_count: number }>(`/api/complaints/${c.id}/messages`)
      setItems(res.items)
      if (res.unread_count > 0) await api(`/api/complaints/${c.id}/messages/read`, { method: 'PATCH' })
    } catch (e) { setErr(errText(e)) }
  }, [c.id])
  useEffect(() => { void load(); const t = setInterval(() => void load(), 20000); return () => clearInterval(t) }, [load])
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [items?.length])

  async function send(ev: FormEvent) {
    ev.preventDefault()
    setBusy(true); setErr('')
    try { await api(`/api/complaints/${c.id}/messages`, { json: { content: text.trim() } }); setText(''); await load() } catch (e) { setErr(errText(e)) } finally { setBusy(false) }
  }

  return (
    <Card>
      <h2 className="font-semibold text-slate-900">Messages</h2>
      {!items ? <Loading /> : (
        <div className="mt-3 max-h-80 space-y-2 overflow-y-auto pr-1">
          {items.map((m) => {
            const mine = m.sender_id === user.id
            return (
              <div key={m.id} className={`flex ${mine ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[80%] rounded-2xl px-3.5 py-2 text-sm ${mine ? 'bg-blue-700 text-white' : 'bg-slate-100 text-slate-900'}`}>
                  <p className={`text-xs font-semibold ${mine ? 'text-blue-100' : 'text-slate-500'}`}>{mine ? 'You' : m.sender_name}</p>
                  <p className="whitespace-pre-wrap">{m.content}</p>
                  <p className={`mt-1 text-[10px] ${mine ? 'text-blue-200' : 'text-slate-400'}`}>{fmt(m.created_at)}</p>
                </div>
              </div>
            )
          })}
          {!items.length && <p className="py-4 text-center text-sm text-slate-500">No messages yet.</p>}
          <div ref={end} />
        </div>
      )}
      {err && <div className="mt-3"><Alert>{err}</Alert></div>}
      {c.is_withdrawn ? <p className="mt-3 text-sm text-slate-500">Messaging is disabled for withdrawn complaints.</p>
        : canSend ? (
          <form className="mt-3 flex gap-2" onSubmit={send}>
            <input aria-label="Message" required className={inputCls + ' mt-0'} placeholder="Write a message..." value={text} onChange={(e) => setText(e.target.value)} />
            <button className={btnPrimary} disabled={busy}>Send</button>
          </form>
        ) : <p className="mt-3 text-sm text-slate-500">You have read-only access to this conversation.</p>}
    </Card>
  )
}

function Revisions({ id }: { id: number }) {
  const [items, setItems] = useState<Revision[] | null>(null)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(false)
  async function toggle() {
    setOpen(!open)
    if (!items) { try { setItems(await api<Revision[]>(`/api/complaints/${id}/revisions`)) } catch (e) { setErr(errText(e)) } }
  }
  return (
    <Card>
      <button className="font-semibold text-slate-900" onClick={toggle}>Edit history {open ? '(hide)' : '(show)'}</button>
      {open && (err ? <div className="mt-3"><Alert>{err}</Alert></div> : !items ? <Loading /> : (
        <ul className="mt-3 space-y-3">
          {items.map((r) => (
            <li key={r.id} className="rounded-lg bg-slate-50 p-3 text-sm"><p className="text-xs text-slate-500">Edited {fmt(r.edited_at)} - previous version</p><p className="mt-1 font-medium">{r.old_title}</p><p className="whitespace-pre-wrap text-slate-600">{r.old_description}</p><p className="mt-1 text-xs text-slate-500">Category: {label(r.old_category)}</p></li>
          ))}
          {!items.length && <li className="text-sm text-slate-500">No edits.</li>}
        </ul>
      ))}
    </Card>
  )
}

export default function ComplaintDetail({ id, user }: { id: number; user: AuthUser }) {
  const [c, setC] = useState<Complaint | null>(null)
  const [hist, setHist] = useState<HistoryEvent[]>([])
  const [error, setError] = useState('')
  const [panel, setPanel] = useState<PanelName>(null)

  const load = useCallback(async () => {
    try {
      const [cc, h] = await Promise.all([api<Complaint>(`/api/complaints/${id}`), api<HistoryEvent[]>(`/api/complaints/${id}/history`)])
      setC(cc); setHist(h); setError('')
    } catch (e) { setError(errText(e)) }
  }, [id])
  useEffect(() => { setC(null); setPanel(null); void load() }, [load])

  if (error && !c) return <><a href="#/complaints" className="text-sm text-blue-700 hover:underline">Back to complaints</a><div className="mt-4"><Alert>{error}</Alert></div></>
  if (!c) return <Loading />

  const authority = c.access_level === 'HANDLE'
  const owner = !authority && c.complainant_role === user.role
  const open = !c.is_withdrawn
  const live = open && c.status !== 'RESOLVED'
  const done = () => { setPanel(null); void load() }
  const actions: [PanelName, string, boolean][] = [
    ['status', 'Change status', authority && open],
    ['priority', 'Override priority', authority && live],
    ['escalate', user.role === 'PROCTOR' ? 'Escalate to HOD' : 'Escalate to Principal', authority && live && (user.role === 'PROCTOR' || user.role === 'HOD')],
    ['edit', 'Edit', owner && live],
    ['withdraw', 'Withdraw', owner && live],
  ]
  const shown = actions.filter((a) => a[2])
  const meta: [string, ReactNode][] = [
    ['Category', label(c.selected_category)], ['Assigned to', c.assigned_authority_name ?? '-'], ['Filed', fmt(c.created_at)],
    ['Initial priority', <Badge key="i" value={c.initial_priority} />], ['AI priority', <Badge key="a" value={c.ai_priority} />],
    ['Last assessed', fmt(c.last_assessed_at)],
  ]

  return (
    <>
      <a href="#/complaints" className="text-sm text-blue-700 hover:underline">Back to complaints</a>
      <div className="mt-3 grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <div className="space-y-4">
          <Card>
            <p className="font-mono text-xs text-slate-500">{c.complaint_code}</p>
            <h1 className="mt-1 text-2xl font-bold text-slate-900">{c.title}</h1>
            <div className="mt-3 flex flex-wrap gap-2">
              {c.is_withdrawn ? <Badge value="WITHDRAWN" /> : <Badge value={c.status} />}
              <Badge value={c.current_priority} text={`${label(c.current_priority)} priority`} />
              {c.is_edited && <Badge value="LOW" text="Edited" />}
              {c.mismatch_flag && <Badge value="WARN" text={`AI suggests ${c.ai_category ? label(c.ai_category) : 'another category'}`} />}
              {c.ai_status === 'FAILED' && <Badge value="WARN" text="AI assessment pending retry" />}
            </div>
            <p className="mt-4 whitespace-pre-wrap text-slate-800">{c.description}</p>
            {c.attachments.length > 0 && <div className="mt-4 flex flex-wrap gap-3">{c.attachments.map((a) => <AuthImage key={a.id} url={a.url} name={a.file_name} />)}</div>}
            {c.priority_override_reason && <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">Priority manually set: {c.priority_override_reason}</p>}
            {c.is_withdrawn && <p className="mt-4 rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-700">Withdrawn on {fmt(c.withdrawn_at)}. This complaint is closed.</p>}
          </Card>
          <Messages c={c} user={user} canSend={authority || owner} />
          {owner && <Revisions id={c.id} />}
        </div>
        <div className="space-y-4">
          <Card>
            <dl className="space-y-2.5 text-sm">{meta.map(([k, v]) => <div key={k} className="flex items-center justify-between gap-3"><dt className="text-slate-500">{k}</dt><dd className="text-right font-medium text-slate-900">{v}</dd></div>)}</dl>
            {shown.length > 0 && <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-4">{shown.map(([k, text]) => <button key={k} className={panel === k ? btnPrimary : btnGhost} onClick={() => setPanel(panel === k ? null : k)}>{text}</button>)}</div>}
            {panel === 'status' && <PanelBox title="Change status" onClose={() => setPanel(null)}><StatusForm c={c} done={done} /></PanelBox>}
            {panel === 'priority' && <PanelBox title="Override priority" onClose={() => setPanel(null)}><PriorityForm c={c} done={done} /></PanelBox>}
            {panel === 'escalate' && <PanelBox title="Escalate" onClose={() => setPanel(null)}><EscalateForm c={c} user={user} done={done} /></PanelBox>}
            {panel === 'edit' && <PanelBox title="Edit complaint" onClose={() => setPanel(null)}><EditForm c={c} done={done} /></PanelBox>}
            {panel === 'withdraw' && <PanelBox title="Withdraw complaint" onClose={() => setPanel(null)}><WithdrawForm c={c} done={done} /></PanelBox>}
          </Card>
          <Card>
            <h2 className="font-semibold text-slate-900">Timeline</h2>
            <ol className="mt-3 space-y-3 border-l-2 border-slate-200 pl-4">
              {hist.map((h, i) => (
                <li key={i} className="text-sm"><p className="text-slate-900">{h.summary}</p><p className="text-xs text-slate-500">{h.actor_name ? `${h.actor_name} - ` : ''}{fmt(h.occurred_at)}</p></li>
              ))}
              {!hist.length && <li className="text-sm text-slate-500">No activity yet.</li>}
            </ol>
          </Card>
        </div>
      </div>
    </>
  )
}
