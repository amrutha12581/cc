export type Role = 'STUDENT' | 'STAFF' | 'PROCTOR' | 'HOD' | 'PRINCIPAL'
export type Category = 'ACADEMIC' | 'DEPARTMENT' | 'INFRASTRUCTURE' | 'OTHER' | 'STUDENT_RELATED'
export type Status = 'PENDING' | 'IN_PROGRESS' | 'RESOLVED'
export type Priority = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'

export type AuthUser = { id: number; name: string; role: Role; department: string | null; must_change_password: boolean }
export type LoginResult = { access_token: string; token_type: string; user: AuthUser }

export type Attachment = { id: number; file_name: string; file_type: string; url: string }

export type Complaint = {
  id: number
  complaint_code: string
  title: string
  description: string
  selected_category: Category
  complainant_role: Role
  ai_category: Category | null
  mismatch_flag: boolean | null
  status: Status
  ai_status: 'OK' | 'FAILED' | 'PENDING'
  ai_priority: Priority
  initial_priority: Priority
  current_priority: Priority
  priority_score: number
  priority_overridden_by: number | null
  priority_override_reason: string | null
  seriousness: number | null
  last_assessed_at: string | null
  created_at: string
  version: number
  withdrawn_at: string | null
  is_withdrawn: boolean
  is_edited: boolean
  assigned_authority_name: string | null
  access_level: string | null
  attachments: Attachment[]
}
export type ComplaintList = { items: Complaint[]; total: number; page: number; page_size: number }
export type HistoryEvent = { type: string; summary: string; occurred_at: string; actor_id: number | null; actor_name: string | null; details: Record<string, unknown> }
export type Revision = { id: number; edited_by: number; old_title: string; old_description: string; old_category: Category; changes_json: Record<string, unknown>; edited_at: string }
export type Msg = { id: number; complaint_id: number; sender_id: number; sender_name: string; receiver_id: number; content: string; created_at: string; read_at: string | null }
export type Notif = { id: number; complaint_id: number | null; notification_type: string; message: string; created_at: string; read_at: string | null }
export type RosterStudent = { usn: string; name: string }
export type SearchStudent = { usn: string; name: string; already_assigned: boolean }

export const STUDENT_CATEGORIES: Category[] = ['ACADEMIC', 'DEPARTMENT', 'INFRASTRUCTURE', 'OTHER']
export const STAFF_CATEGORIES: Category[] = ['STUDENT_RELATED', 'DEPARTMENT', 'INFRASTRUCTURE', 'OTHER']
export const categoriesFor = (role: Role): Category[] => (role === 'STUDENT' ? STUDENT_CATEGORIES : STAFF_CATEGORIES)
export const canFile = (role: Role) => role !== 'PRINCIPAL'
