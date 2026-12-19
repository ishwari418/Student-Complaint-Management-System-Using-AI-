export type UserRole = 'student' | 'admin' | 'staff'

export interface DepartmentBrief {
  id: string
  name: string
  code: string
}

export interface CourseBrief {
  id: string
  name: string
  code: string
  department_id?: string | null
}

export interface HostelBrief {
  id: string
  name: string
  code: string
  hostel_type?: string
}

export interface UserProfile {
  id: string
  role: UserRole
  full_name: string
  email: string
  phone_number?: string | null
  prn?: string | null
  department?: DepartmentBrief | null
  course?: CourseBrief | null
  academic_year?: string | null
  semester?: string | null
  division?: string | null
  is_hostel_resident: boolean
  hostel?: HostelBrief | null
  room_number?: string | null
  is_email_verified: boolean
  is_roster_verified: boolean
  is_super_admin: boolean
  can_view_confidential: boolean
  can_view_disclosed_identity: boolean
  staff_departments: DepartmentBrief[]
  last_login_at?: string | null
  created_at: string
}

export interface CategoryItem {
  id: string
  subcategory: string
  is_sensitive_default: boolean
}

export interface BootstrapMeta {
  college_name: string
  departments: DepartmentBrief[]
  courses: CourseBrief[]
  hostels: HostelBrief[]
  categories: Record<string, CategoryItem[]>
}

export interface AttachmentItem {
  id: string
  kind: string
  safe_display_name: string
  content_type: string
  file_size_bytes: number
  uploaded_by_role: string
  created_at: string
  download_url: string
}

export interface StatusHistoryItem {
  id: string
  previous_status?: string | null
  new_status: string
  changed_by_role: string
  changed_by_label: string
  remarks?: string | null
  created_at: string
}

export interface CommentItem {
  id: string
  author_role: string
  author_display_label: string
  visibility: string
  body: string
  created_at: string
}

export interface AIAnalysisSummary {
  id: string
  model_used: string
  summary?: string | null
  suggested_category?: string | null
  suggested_subcategory?: string | null
  suggested_priority?: string | null
  suggested_department?: string | null
  keywords: string[]
  reasoning?: string | null
  similar_complaint_ids: string[]
  recommended_actions: string[]
  confidence?: number | null
  status: string
  error_message?: string | null
  created_at: string
}

export interface FeedbackItem {
  id: string
  rating: number
  comment?: string | null
  is_satisfied: boolean
  created_at: string
}

export interface DisclosedStudentIdentity {
  full_name: string
  prn?: string | null
  email: string
  department?: string | null
  course?: string | null
  academic_year?: string | null
  semester?: string | null
  division?: string | null
  is_hostel_resident: boolean
  hostel_name?: string | null
  room_number?: string | null
  consented_at?: string | null
}

export interface ComplaintSummary {
  id: string
  complaint_code: string
  title: string
  main_category: string
  subcategory: string
  location: string
  room_number?: string | null
  hostel_name?: string | null
  status: string
  ai_priority?: string | null
  final_priority: string
  is_confidential: boolean
  assigned_department_id?: string | null
  assigned_department_name?: string | null
  assigned_staff_id?: string | null
  assigned_staff_name?: string | null
  resolution_verified: boolean
  is_overdue: boolean
  share_identity: boolean
  identity_display: string
  created_at: string
  updated_at: string
  resolved_at?: string | null
  closed_at?: string | null
}

export interface SimilarComplaintItem {
  id: string
  complaint_code: string
  title: string
  main_category: string
  subcategory: string
  location: string
  status: string
  final_priority: string
  similarity_score: number
  created_at: string
}

export interface ComplaintDetail extends ComplaintSummary {
  description: string
  resolution_summary?: string | null
  rejection_reason?: string | null
  due_at?: string | null
  reopened_count: number
  attachments: AttachmentItem[]
  status_history: StatusHistoryItem[]
  comments: CommentItem[]
  latest_ai_analysis?: AIAnalysisSummary | null
  feedback?: FeedbackItem | null
  similar_complaints: SimilarComplaintItem[]
  identity_consented_at?: string | null
  consent_statement?: string | null
  staff_identity_authorized?: boolean
  disclosed_student?: DisclosedStudentIdentity | null
  can_reopen?: boolean
  can_submit_feedback?: boolean
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface StudentDashboardData {
  total: number
  pending: number
  under_review: number
  assigned: number
  in_progress: number
  waiting_for_student: number
  resolved: number
  closed: number
  rejected: number
  reopened: number
  recent_complaints: ComplaintSummary[]
}

export interface AdminDashboardData {
  total_complaints: number
  registered_today: number
  pending: number
  under_review: number
  in_progress: number
  high_priority: number
  resolved: number
  overdue: number
  daily_trends: { date: string; full_date: string; submitted: number; resolved: number }[]
  category_distribution: { name: string; count: number }[]
  department_distribution: { name: string; count: number }[]
  status_distribution: { name: string; count: number }[]
  monthly_resolution_trends: { month: string; submitted: number; resolved: number }[]
  priority_distribution: { name: string; count: number }[]
  recent_complaints: ComplaintSummary[]
  urgent_complaints: ComplaintSummary[]
}

export interface StaffDashboardData {
  total_assigned: number
  assigned: number
  in_progress: number
  waiting_for_student: number
  resolved: number
  reopened: number
  recent_complaints: ComplaintSummary[]
}

export interface NotificationItem {
  id: string
  complaint_id?: string | null
  notification_type: string
  title: string
  message: string
  is_read: boolean
  read_at?: string | null
  created_at: string
}

export interface ChatSessionItem {
  id: string
  assistant_type: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

export interface ChatMessageItem {
  id: string
  role: string
  content: string
  tool_calls_audit?: Record<string, unknown>[] | null
  created_at: string
}

export interface AuditLogItem {
  id: string
  actor_user_id?: string | null
  actor_role?: string | null
  action: string
  entity_type?: string | null
  entity_id?: string | null
  ip_address?: string | null
  details?: Record<string, unknown> | null
  created_at: string
}
