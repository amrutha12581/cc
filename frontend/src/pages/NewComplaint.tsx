import { useState, type FormEvent } from 'react'
import { api, errText } from '../api'
import { Alert, Card, Field, PageTitle, btnGhost, btnPrimary, checkImages, inputCls, label } from '../ui'
import { categoriesFor, type AuthUser, type Category, type Complaint } from '../types'

export default function NewComplaint({ user }: { user: AuthUser }) {
  const cats = categoriesFor(user.role)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState<Category>(cats[0])
  const [usn, setUsn] = useState('')
  const [studentName, setStudentName] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function lookup() {
    setStudentName(''); setError('')
    try {
      const s = await api<{ usn: string; name: string }>('/api/users/students/lookup', { query: { usn: usn.trim() } })
      setStudentName(`${s.name} (${s.usn})`)
    } catch (e) { setError(errText(e)) }
  }

  function pick(list: FileList | null) {
    const picked = Array.from(list ?? [])
    const problem = checkImages(picked)
    setError(problem)
    setFiles(problem ? [] : picked)
  }

  async function submit(ev: FormEvent) {
    ev.preventDefault()
    setError('')
    setBusy(true)
    try {
      const form = new FormData()
      form.set('title', title.trim())
      form.set('description', description.trim())
      form.set('category', category)
      if (category === 'STUDENT_RELATED') form.set('target_usn', usn.trim())
      files.forEach((f) => form.append('images', f))
      const created = await api<Complaint>('/api/complaints', { method: 'POST', form })
      window.location.hash = created?.id ? `#/complaints/${created.id}` : '#/complaints'
    } catch (e) { setError(errText(e)) } finally { setBusy(false) }
  }

  return (
    <>
      <PageTitle>New complaint</PageTitle>
      <Card className="max-w-2xl">
        <form className="space-y-5" onSubmit={submit}>
          <Field name="Title"><input required className={inputCls} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
          <Field name="Description"><textarea required rows={6} className={inputCls} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <Field name="Category" hint={category === 'ACADEMIC' ? 'Academic complaints go to your current Proctor.' : category === 'OTHER' ? 'Other complaints go to the Principal.' : category === 'STUDENT_RELATED' ? 'Goes to that student\'s Proctor (or their HOD).' : 'Goes to your department HOD.'}>
            <select className={inputCls} value={category} onChange={(e) => setCategory(e.target.value as Category)}>{cats.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select>
          </Field>
          {category === 'STUDENT_RELATED' && (
            <div>
              <Field name="Student USN"><input required className={inputCls} value={usn} onChange={(e) => { setUsn(e.target.value.toUpperCase()); setStudentName('') }} /></Field>
              <button type="button" className={btnGhost + ' mt-2'} disabled={!usn.trim()} onClick={lookup}>Check student</button>
              {studentName && <p className="mt-2 text-sm text-green-700">Found: {studentName}</p>}
            </div>
          )}
          <Field name="Images (optional)" hint="Up to 3 images - JPG, PNG or WebP, 5 MB each.">
            <input type="file" accept="image/jpeg,image/png,image/webp" multiple className="mt-1 block w-full text-sm" onChange={(e) => pick(e.target.files)} />
          </Field>
          {error && <Alert>{error}</Alert>}
          <div className="flex gap-3"><button className={btnPrimary} disabled={busy}>{busy ? 'Submitting...' : 'Submit complaint'}</button><a href="#/complaints" className={btnGhost}>Cancel</a></div>
        </form>
      </Card>
    </>
  )
}
