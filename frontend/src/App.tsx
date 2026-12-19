import { FormEvent, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ChevronRight,
  ClipboardList,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Search,
  Send,
  ShieldCheck,
  UserRound,
  Users,
  X,
} from 'lucide-react'
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from './contexts/AuthContext'
import { api, ApiError } from './services/api'
import { useNotifications } from './hooks/useNotifications'
import type {
  AdminDashboardData,
  BootstrapMeta,
  ChatMessageItem,
  ChatSessionItem,
  ComplaintDetail,
  ComplaintSummary,
  PaginatedResponse,
  StaffDashboardData,
  StudentDashboardData,
  UserRole,
} from './types'

const roleHome: Record<UserRole, string> = {
  student: '/student',
  admin: '/admin',
  staff: '/staff',
}

function formatDate(value?: string) {
  if (!value) return '-'
  return new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function StatusBadge({ status }: { status: string }) {
  const tone =
    status === 'Resolved' || status === 'Closed' ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : status === 'Rejected' ? 'bg-red-50 text-red-700 border-red-200'
        : status === 'In Progress' ? 'bg-blue-50 text-blue-700 border-blue-200'
          : 'bg-amber-50 text-amber-700 border-amber-200'
  return <span className={`inline-flex rounded-full border px-2.5 py-1 text-xs font-semibold ${tone}`}>{status}</span>
}

function PriorityBadge({ priority }: { priority: string }) {
  const tone =
    priority === 'Critical' ? 'bg-red-600 text-white'
      : priority === 'High' ? 'bg-orange-100 text-orange-700'
        : priority === 'Medium' ? 'bg-blue-100 text-blue-700'
          : 'bg-slate-100 text-slate-600'
  return <span className={`inline-flex rounded-full px-2.5 py-1 text-xs font-semibold ${tone}`}>{priority}</span>
}

function App() {
  const { user, loading } = useAuth()
  if (loading) return <div className="flex min-h-screen items-center justify-center"><div className="h-8 w-8 animate-spin rounded-full border-4 border-navy-100 border-t-navy-700" /></div>
  return (
    <Routes>
      <Route path="/login" element={!user ? <AuthPage mode="login" /> : <Navigate to={roleHome[user.role]} replace />} />
      <Route path="/register" element={!user ? <AuthPage mode="register" /> : <Navigate to={roleHome[user.role]} replace />} />
      <Route path="/forgot-password" element={!user ? <ForgotPassword /> : <Navigate to={roleHome[user.role]} replace />} />
      <Route path="/student/*" element={user?.role === 'student' ? <StudentPortal /> : <Navigate to="/login" replace />} />
      <Route path="/admin/*" element={user?.role === 'admin' ? <AdminPortal /> : <Navigate to="/login" replace />} />
      <Route path="/staff/*" element={user?.role === 'staff' ? <StaffPortal /> : <Navigate to="/login" replace />} />
      <Route path="*" element={user ? <Navigate to={roleHome[user.role]} replace /> : <Navigate to="/login" replace />} />
    </Routes>
  )
}

function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [meta, setMeta] = useState<BootstrapMeta | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [registerDone, setRegisterDone] = useState('')

  useEffect(() => {
    api.get<BootstrapMeta>('/meta/bootstrap').then(setMeta).catch(() => setError('Unable to connect to CampusCare server.'))
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setBusy(true)
    const form = new FormData(event.currentTarget)
    try {
      if (mode === 'login') {
        const profile = await login(String(form.get('email')), String(form.get('password')))
        navigate(roleHome[profile.role], { replace: true })
      } else {
        const payload = {
          full_name: form.get('full_name'),
          prn: form.get('prn'),
          email: form.get('email'),
          password: form.get('password'),
          phone_number: form.get('phone_number') || null,
          department_id: form.get('department_id'),
          course_id: form.get('course_id'),
          academic_year: form.get('academic_year'),
          semester: form.get('semester'),
          division: form.get('division'),
          is_hostel_resident: form.get('is_hostel_resident') === 'true',
          hostel_id: form.get('hostel_id') || null,
          room_number: form.get('room_number') || null,
        }
        await api.post('/auth/register', payload)
        setRegisterDone('Account created. You can now sign in.')
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'The request could not be completed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[1.05fr_0.95fr]">
      <section className="hidden bg-navy-900 px-12 py-10 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10"><ShieldCheck size={22} /></div><div><p className="font-bold">CampusCare</p><p className="text-xs text-blue-200">College resolution platform</p></div></div>
        <div className="max-w-xl">
          <p className="mb-5 text-sm font-semibold uppercase tracking-[0.24em] text-blue-300">Privacy-first support</p>
          <h1 className="text-4xl font-bold leading-tight">Report concerns with confidence.</h1>
          <p className="mt-5 max-w-lg leading-7 text-blue-100">Track campus, department, and hostel complaints securely through one transparent resolution workflow.</p>
        </div>
        <p className="text-xs text-blue-200">© {new Date().getFullYear()} CampusCare</p>
      </section>
      <section className="flex items-center justify-center px-5 py-10">
        <div className="w-full max-w-xl">
          <div className="mb-8 text-center lg:text-left"><div className="mb-4 flex items-center justify-center gap-2 lg:hidden"><ShieldCheck className="text-navy-700" /><b>CampusCare</b></div><h2 className="text-2xl font-bold text-slate-900">{mode === 'login' ? 'Welcome back' : 'Create student account'}</h2><p className="mt-1 text-sm text-slate-500">{mode === 'login' ? 'Sign in to your CampusCare account.' : 'Use your official student information.'}</p></div>
          {error && <div className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">{error}</div>}
          {registerDone && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">{registerDone}</div>}
          <form onSubmit={submit} className="space-y-4">
            {mode === 'register' && (
              <>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Full name" name="full_name" required />
                  <Field label="PRN / Student ID" name="prn" required />
                  <Field label="College email" name="email" type="email" required />
                  <Field label="Phone number" name="phone_number" />
                  <label><span className="label-text">Department</span><select name="department_id" className="input-field" required><option value="">Select department</option>{meta?.departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
                  <label><span className="label-text">Course / Branch</span><select name="course_id" className="input-field" required><option value="">Select course</option>{meta?.courses.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
                  <Field label="Academic year" name="academic_year" placeholder="TE / Third Year" required />
                  <Field label="Semester" name="semester" placeholder="6" required />
                  <Field label="Division" name="division" placeholder="A" maxLength={50} required />
                  <label><span className="label-text">Password</span><input name="password" type="password" className="input-field" minLength={8} required /></label>
                  <label><span className="label-text">Hostel resident</span><select name="is_hostel_resident" className="input-field" defaultValue="false"><option value="false">No</option><option value="true">Yes</option></select></label>
                  <label><span className="label-text">Hostel name</span><select name="hostel_id" className="input-field"><option value="">Not applicable</option>{meta?.hostels.map(h => <option key={h.id} value={h.id}>{h.name}</option>)}</select></label>
                  <Field label="Room number (optional)" name="room_number" />
                </div>
              </>
            )}
            {mode === 'login' && <>
              <Field label="College email" name="email" type="email" required />
              <label><span className="label-text">Password</span><input name="password" type="password" className="input-field" required /></label>
              <button type="button" onClick={() => navigate('/forgot-password')} className="text-sm font-medium text-navy-700">Forgot password?</button>
            </>}
            <button className="btn-primary w-full" disabled={busy || Boolean(mode === 'register' && registerDone)}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
          </form>
          <p className="mt-6 text-center text-sm text-slate-500">{mode === 'login' ? 'New student?' : 'Already have an account?' } <button onClick={() => navigate(mode === 'login' ? '/register' : '/login')} className="font-semibold text-navy-700">{mode === 'login' ? 'Create account' : 'Sign in'}</button></p>
        </div>
      </section>
    </main>
  )
}

function Field({ label, name, type = 'text', required, placeholder, maxLength }: { label: string; name: string; type?: string; required?: boolean; placeholder?: string; maxLength?: number }) {
  return <label><span className="label-text">{label}</span><input name={name} type={type} className="input-field" required={required} placeholder={placeholder} maxLength={maxLength} /></label>
}

function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  return <main className="flex min-h-screen items-center justify-center px-5"><div className="card w-full max-w-md p-6"><h1 className="text-xl font-bold">Reset password</h1><p className="mt-1 text-sm text-slate-500">Enter your college email.</p>{message && <div className="mt-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-700">{message}</div>}<form className="mt-5 space-y-4" onSubmit={async e => { e.preventDefault(); setBusy(true); try { const r = await api.post<{ message: string; reset_token_dev?: string }>('/auth/forgot-password', { email }); setMessage(r.reset_token_dev ? `Reset token (development): ${r.reset_token_dev}` : r.message) } finally { setBusy(false) } }}><input type="email" required className="input-field" value={email} onChange={e => setEmail(e.target.value)} /><button className="btn-primary w-full" disabled={busy}>Send reset request</button></form></div></main>
}

type NavItem = { label: string; path: string; icon: typeof LayoutDashboard }

function Shell({ title, items, children }: { title: string; items: NavItem[]; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const { user, logout } = useAuth()
  const { unreadCount, markAllRead } = useNotifications(Boolean(user))
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <div className="min-h-screen bg-slate-50">
      {open && <button aria-label="Close navigation" className="fixed inset-0 z-40 bg-slate-950/30 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={`fixed inset-y-0 left-0 z-50 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform lg:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="flex h-16 items-center gap-3 border-b border-slate-100 px-5"><div className="flex h-9 w-9 items-center justify-center rounded-lg bg-navy-800 text-white"><ShieldCheck size={20} /></div><div><p className="font-bold text-slate-900">CampusCare</p><p className="text-[11px] text-slate-500">{title}</p></div><button className="ml-auto lg:hidden" onClick={() => setOpen(false)}><X size={18} /></button></div>
        <nav className="flex-1 space-y-1 overflow-y-auto p-3">
          {items.map(item => {
            const Icon = item.icon
            const active = location.pathname === item.path || location.pathname.startsWith(`${item.path}/`)
            return <button key={item.path} onClick={() => { navigate(item.path); setOpen(false) }} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm font-medium transition ${active ? 'bg-navy-50 text-navy-800' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'}`}><Icon size={18} /><span>{item.label}</span></button>
          })}
        </nav>
        <div className="border-t border-slate-100 p-3"><div className="mb-2 flex items-center gap-3 rounded-lg px-3 py-2"><div className="flex h-9 w-9 items-center justify-center rounded-full bg-navy-100 text-sm font-bold text-navy-800">{user?.full_name?.slice(0, 1)}</div><div className="min-w-0"><p className="truncate text-sm font-semibold">{user?.full_name}</p><p className="truncate text-xs capitalize text-slate-500">{user?.role}</p></div></div><button onClick={async () => { await logout(); navigate('/login') }} className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-red-600 hover:bg-red-50"><LogOut size={18} />Logout</button></div>
      </aside>
      <div className="lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6 lg:px-8"><button className="mr-3 rounded-lg p-2 hover:bg-slate-100 lg:hidden" onClick={() => setOpen(true)}><Menu size={20} /></button><div className="min-w-0"><p className="truncate text-sm font-semibold text-slate-900">{title}</p></div><button onClick={markAllRead} className="ml-auto relative rounded-lg p-2 text-slate-500 hover:bg-slate-100" title="Mark notifications as read"><Bell size={20} />{unreadCount > 0 && <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-red-500" />}</button></header>
        <main className="mx-auto max-w-[1440px] p-4 sm:p-6 lg:p-8">{children}</main>
      </div>
    </div>
  )
}

function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) {
  return <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h1 className="text-xl font-bold text-slate-900 sm:text-2xl">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>{action}</div>
}

function StatCard({ label, value, icon: Icon, tone = 'blue' }: { label: string; value: number | string; icon: typeof LayoutDashboard; tone?: 'blue' | 'amber' | 'green' | 'red' }) {
  const tones = { blue: 'bg-blue-50 text-blue-700', amber: 'bg-amber-50 text-amber-700', green: 'bg-emerald-50 text-emerald-700', red: 'bg-red-50 text-red-700' }
  return <div className="card p-4 sm:p-5"><div className="flex items-start justify-between"><div><p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p><p className="mt-2 text-2xl font-bold text-slate-900">{value}</p></div><div className={`flex h-10 w-10 items-center justify-center rounded-lg ${tones[tone]}`}><Icon size={20} /></div></div></div>
}

function ComplaintTable({ items, onOpen, empty = 'No complaints found.' }: { items: ComplaintSummary[]; onOpen: (id: string) => void; empty?: string }) {
  if (!items.length) return <div className="card p-10 text-center text-sm text-slate-500">{empty}</div>
  return <div className="card overflow-hidden"><div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="border-b bg-slate-50 text-xs uppercase tracking-wide text-slate-500"><tr><th className="px-4 py-3">Complaint</th><th className="px-4 py-3">Category</th><th className="px-4 py-3">Status</th><th className="px-4 py-3">Priority</th><th className="px-4 py-3">Updated</th><th className="px-4 py-3"></th></tr></thead><tbody className="divide-y divide-slate-100">{items.map(c => <tr key={c.id} className="hover:bg-slate-50"><td className="px-4 py-3"><button onClick={() => onOpen(c.id)} className="text-left"><span className="block font-semibold text-navy-800">{c.complaint_code}</span><span className="block max-w-xs truncate text-slate-700">{c.title}</span></button></td><td className="px-4 py-3 text-slate-600">{c.main_category}<span className="block text-xs text-slate-400">{c.subcategory}</span></td><td className="px-4 py-3"><StatusBadge status={c.status} /></td><td className="px-4 py-3"><PriorityBadge priority={c.final_priority} /></td><td className="whitespace-nowrap px-4 py-3 text-xs text-slate-500">{formatDate(c.updated_at)}</td><td className="px-4 py-3"><button onClick={() => onOpen(c.id)} className="rounded-lg p-2 text-slate-400 hover:bg-slate-100 hover:text-navy-700"><ChevronRight size={18} /></button></td></tr>)}</tbody></table></div></div>
}

function StudentPortal() {
  const items: NavItem[] = [
    { label: 'Dashboard', path: '/student', icon: LayoutDashboard },
    { label: 'Submit Complaint', path: '/student/submit', icon: ClipboardList },
    { label: 'My Complaints', path: '/student/complaints', icon: FileText },
    { label: 'CampusCare AI', path: '/student/ai', icon: MessageSquareText },
    { label: 'Notifications', path: '/student/notifications', icon: Bell },
    { label: 'My Profile', path: '/student/profile', icon: UserRound },
  ]
  return <Shell title="Student Portal" items={items}><Routes><Route index element={<StudentDashboard />} /><Route path="submit" element={<ComplaintSubmit />} /><Route path="complaints" element={<StudentComplaints />} /><Route path="complaints/:id" element={<ComplaintDetailPage />} /><Route path="ai" element={<AIChat mode="student" />} /><Route path="notifications" element={<NotificationsPage />} /><Route path="profile" element={<ProfilePage />} /><Route path="*" element={<Navigate to="/student" replace />} /></Routes></Shell>
}

function StudentDashboard() {
  const [data, setData] = useState<StudentDashboardData | null>(null)
  const navigate = useNavigate()
  useEffect(() => { api.get<StudentDashboardData>('/student/dashboard').then(setData).catch(() => setData(null)) }, [])
  if (!data) return <div className="card h-64 animate-pulse bg-slate-100" />
  return <><PageHeader title="Student dashboard" subtitle="Your complaint activity and resolution progress" action={<button className="btn-primary" onClick={() => navigate('/student/submit')}><ClipboardList size={16} />Submit complaint</button>} /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><StatCard label="Total" value={data.total} icon={ClipboardList} /><StatCard label="Pending" value={data.pending} icon={AlertTriangle} tone="amber" /><StatCard label="In progress" value={data.in_progress} icon={BarChart3} tone="blue" /><StatCard label="Resolved" value={data.resolved} icon={ShieldCheck} tone="green" /></div><div className="mt-6 grid gap-4 sm:grid-cols-4">{[{ l: 'Under review', v: data.under_review }, { l: 'Assigned', v: data.assigned }, { l: 'Reopened', v: data.reopened }, { l: 'Waiting', v: data.waiting_for_student }].map(x => <div className="rounded-lg border border-slate-200 bg-white px-4 py-3"><p className="text-xs text-slate-500">{x.l}</p><p className="mt-1 text-lg font-bold">{x.v}</p></div>)}</div><div className="mt-8"><h2 className="mb-3 font-bold text-slate-900">Recent complaints</h2><ComplaintTable items={data.recent_complaints} onOpen={id => navigate(`/student/complaints/${id}`)} /></div></>
}

function StudentComplaints() {
  const [data, setData] = useState<PaginatedResponse<ComplaintSummary> | null>(null)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const navigate = useNavigate()
  async function load() {
    const params = new URLSearchParams({ page: '1', page_size: '30' })
    if (search) params.set('search', search)
    if (status) params.set('status', status)
    if (category) params.set('main_category', category)
    setData(await api.get<PaginatedResponse<ComplaintSummary>>(`/student/complaints?${params}`))
  }
  useEffect(() => { load() }, [])
  return <><PageHeader title="My complaints" subtitle="Search, filter, and track your submissions" action={<button className="btn-primary" onClick={() => navigate('/student/submit')}>New complaint</button>} /><div className="card mb-4 grid gap-3 p-4 sm:grid-cols-[1fr_180px_180px_auto]"><label className="relative"><Search className="absolute left-3 top-2.5 text-slate-400" size={17} /><input value={search} onChange={e => setSearch(e.target.value)} className="input-field pl-9" placeholder="Complaint ID or title" /></label><select value={category} onChange={e => setCategory(e.target.value)} className="input-field"><option value="">All categories</option><option>Campus</option><option>Department</option><option>Hostel</option></select><select value={status} onChange={e => setStatus(e.target.value)} className="input-field"><option value="">All statuses</option>{['Registered','Under Review','Assigned','In Progress','Waiting for Student','Resolved','Closed','Rejected','Reopened'].map(s => <option key={s}>{s}</option>)}</select><button className="btn-secondary" onClick={load}>Apply</button></div>{data ? <ComplaintTable items={data.items} onOpen={id => navigate(`/student/complaints/${id}`)} /> : <div className="card h-64 animate-pulse bg-slate-100" />}</>
}

function ComplaintSubmit() {
  const { meta } = useAuth()
  const navigate = useNavigate()
  const [category, setCategory] = useState('Campus')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true); setError('')
    const form = new FormData(e.currentTarget)
    form.set('main_category', category)
    try {
      await api.post('/student/complaints', form)
      navigate('/student/complaints')
    } catch (e) { setError(e instanceof ApiError ? e.message : 'Unable to submit complaint.') } finally { setBusy(false) }
  }
  const subs = category === 'Campus' ? ['Classroom Maintenance','Laboratory Equipment','Library Issues','Wi-Fi / Internet','Electricity','Drinking Water','Washroom Cleanliness','Parking','Sports Facilities','Security','Campus Cleanliness','Other'] : category === 'Department' ? ['Faculty-related concerns','Timetable Issues','Practical / Laboratory Sessions','Examination Issues','Attendance Discrepancies','Department Infrastructure','Academic Facilities','Other'] : ['Room Maintenance','Water Supply','Electricity','Mess / Food Quality','Washroom','Cleaning','Wi-Fi','Hostel Security','Furniture','Other']
  return <><PageHeader title="Submit a complaint" subtitle="Provide clear details so the right team can respond" /><form onSubmit={submit} className="card max-w-4xl p-5 sm:p-7"><div className="grid gap-5 sm:grid-cols-2"><Field label="Complaint title" name="title" required /><label><span className="label-text">Main category</span><select className="input-field" value={category} onChange={e => setCategory(e.target.value)}>{['Campus','Department','Hostel'].map(c => <option key={c}>{c}</option>)}</select></label><label><span className="label-text">Subcategory</span><select name="subcategory" className="input-field" required>{subs.map(s => <option key={s}>{s}</option>)}</select></label><Field label="Building / Location" name="location" required /><Field label="Room number (optional)" name="room_number" /><Field label="Hostel name (if applicable)" name="hostel_name" /><label className="sm:col-span-2"><span className="label-text">Detailed description</span><textarea name="description" className="input-field min-h-32" minLength={10} required /></label><label><span className="label-text">Image (optional)</span><input name="image" type="file" accept="image/jpeg,image/png,image/webp" className="input-field" /></label><label><span className="label-text">Document (optional)</span><input name="document" type="file" accept="application/pdf" className="input-field" /></label></div><label className="mt-5 flex gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4"><input name="share_identity" type="checkbox" value="true" className="mt-1" /><span><span className="block text-sm font-semibold text-slate-800">I want to share my identity with the college administration</span><span className="mt-1 block text-xs leading-5 text-slate-600">This is unchecked by default. If left unchecked, administrators and staff see “Anonymous / Identity Protected.” CampusCare retains your internal account association for secure tracking and abuse prevention.</span></span></label>{error && <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</div>}<div className="mt-6 flex justify-end gap-3"><button type="button" className="btn-secondary" onClick={() => navigate(-1)}>Cancel</button><button className="btn-primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit complaint'}</button></div></form></>
}

function ComplaintDetailPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const [data, setData] = useState<ComplaintDetail | null>(null)
  const [error, setError] = useState('')
  async function load() { if (id) setData(await api.get<ComplaintDetail>(`/complaints/${id}`)) }
  useEffect(() => { load().catch(e => setError(e instanceof ApiError ? e.message : 'Unable to load complaint')) }, [id])
  if (error) return <div className="card p-8 text-center text-red-700">{error}</div>
  if (!data) return <div className="card h-96 animate-pulse bg-slate-100" />
  return <><PageHeader title={data.complaint_code} subtitle={data.title} /><div className="grid gap-6 lg:grid-cols-[1fr_340px]"><div className="space-y-6"><section className="card p-5 sm:p-6"><div className="flex flex-wrap items-center gap-2"><StatusBadge status={data.status} /><PriorityBadge priority={data.final_priority} />{data.is_confidential && <span className="rounded-full bg-violet-100 px-2.5 py-1 text-xs font-semibold text-violet-700">Confidential</span>}</div><h2 className="mt-5 text-lg font-bold">{data.title}</h2><p className="mt-3 whitespace-pre-wrap leading-7 text-slate-600">{data.description}</p><dl className="mt-6 grid gap-4 border-t pt-5 sm:grid-cols-3"><div><dt className="text-xs text-slate-500">Category</dt><dd className="mt-1 font-medium">{data.main_category} / {data.subcategory}</dd></div><div><dt className="text-xs text-slate-500">Location</dt><dd className="mt-1 font-medium">{data.location}</dd></div><div><dt className="text-xs text-slate-500">Submitted</dt><dd className="mt-1 font-medium">{formatDate(data.created_at)}</dd></div></dl></section><section className="card p-5"><h3 className="font-bold">Status history</h3><div className="mt-4 space-y-4">{data.status_history.map(h => <div key={h.id} className="relative border-l-2 border-slate-200 pl-4"><p className="text-sm font-semibold">{h.previous_status ? `${h.previous_status} → ${h.new_status}` : h.new_status}</p><p className="text-xs text-slate-500">{h.changed_by_label} · {formatDate(h.created_at)}</p>{h.remarks && <p className="mt-1 text-sm text-slate-600">{h.remarks}</p>}</div>)}</div></section><section className="card p-5"><h3 className="font-bold">Updates and responses</h3><div className="mt-4 space-y-3">{data.comments.map(c => <div key={c.id} className="rounded-lg bg-slate-50 p-3"><p className="text-xs font-semibold text-slate-500">{c.author_display_label}</p><p className="mt-1 text-sm">{c.body}</p></div>)}</div></section></div><aside className="space-y-6"><section className="card p-5"><h3 className="text-sm font-bold">Identity protection</h3><p className="mt-2 rounded-lg bg-slate-50 p-3 text-sm font-semibold text-slate-700">{data.identity_display}</p>{data.disclosed_student && <dl className="mt-4 space-y-2 text-sm"><dt className="text-xs text-slate-500">Shared identity</dt><dd className="font-semibold">{data.disclosed_student.full_name}</dd><dd>{data.disclosed_student.prn}</dd><dd>{data.disclosed_student.email}</dd></dl>}</section><section className="card p-5"><h3 className="text-sm font-bold">AI analysis</h3>{data.latest_ai_analysis ? <><p className="mt-3 text-sm leading-6 text-slate-600">{data.latest_ai_analysis.summary}</p><p className="mt-3 text-xs text-slate-500">Recommended: {data.latest_ai_analysis.suggested_priority} · Confidence {Math.round((data.latest_ai_analysis.confidence || 0) * 100)}%</p></> : <p className="mt-3 text-sm text-slate-500">AI analysis is pending.</p>}</section><section className="card p-5"><h3 className="text-sm font-bold">Attachments</h3>{data.attachments.length ? <div className="mt-3 space-y-2">{data.attachments.map(a => <button key={a.id} className="block w-full rounded-lg border px-3 py-2 text-left text-sm text-navy-700 hover:bg-slate-50" onClick={() => api.fetchAttachmentObjectUrl(a.download_url).then(url => window.open(url, '_blank'))}>{a.safe_display_name}</button>)}</div> : <p className="mt-3 text-sm text-slate-500">No attachments.</p>}</section>{user?.role === 'student' && data.status === 'Resolved' && data.can_reopen && <button className="btn-secondary w-full" onClick={async () => { await api.post(`/student/complaints/${id}/reopen`, { reason: 'The resolution is not satisfactory.' }); await load() }}>Reopen complaint</button>}</aside></div></>
}

function AIChat({ mode }: { mode: 'student' | 'admin' }) {
  const [sessions, setSessions] = useState<ChatSessionItem[]>([])
  const [sessionId, setSessionId] = useState<string | undefined>()
  const [messages, setMessages] = useState<ChatMessageItem[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  async function loadSessions() {
    const rows = await api.get<ChatSessionItem[]>(`/ai/${mode}/sessions`)
    setSessions(rows)
  }
  async function openSession(id: string) {
    setSessionId(id)
    setMessages(await api.get<ChatMessageItem[]>(`/ai/${mode}/sessions/${id}/messages`))
  }
  useEffect(() => { loadSessions() }, [mode])
  async function send(e: FormEvent) {
    e.preventDefault()
    if (!input.trim()) return
    setBusy(true)
    const text = input
    setInput('')
    try {
      const turn = await api.post<{ session_id: string; user_message: ChatMessageItem; assistant_message: ChatMessageItem }>(`/ai/${mode}/chat`, { message: text, session_id: sessionId })
      setSessionId(turn.session_id)
      setMessages(m => [...m, turn.user_message, turn.assistant_message])
      await loadSessions()
    } finally { setBusy(false) }
  }
  return <><PageHeader title={mode === 'student' ? 'CampusCare AI Assistant' : 'Admin AI Assistant'} subtitle="Authorized, database-backed responses" /><div className="grid h-[calc(100vh-220px)] min-h-[520px] gap-4 lg:grid-cols-[220px_1fr]"><aside className="card hidden p-3 lg:block"><button className="btn-primary w-full" onClick={() => { setSessionId(undefined); setMessages([]) }}>New chat</button><div className="mt-3 space-y-1">{sessions.map(s => <button key={s.id} onClick={() => openSession(s.id)} className={`w-full rounded-lg px-3 py-2 text-left text-xs ${sessionId === s.id ? 'bg-navy-50 text-navy-800' : 'text-slate-600 hover:bg-slate-50'}`}>{s.title}</button>)}</div></aside><section className="card flex min-h-0 flex-col"><div className="flex-1 space-y-4 overflow-y-auto p-5">{messages.length === 0 && <div className="flex h-full items-center justify-center text-center text-sm text-slate-400"><div><MessageSquareText className="mx-auto mb-3" /><p>Ask about complaints, procedures, or authorized analytics.</p></div></div>}{messages.map(m => <div key={m.id} className={`max-w-[85%] rounded-xl px-4 py-3 text-sm leading-6 ${m.role === 'user' ? 'ml-auto bg-navy-800 text-white' : 'bg-slate-100 text-slate-700'}`}>{m.content}</div>)}</div><form onSubmit={send} className="flex gap-2 border-t p-3"><input value={input} onChange={e => setInput(e.target.value)} className="input-field" placeholder="Type your question…" disabled={busy} /><button className="btn-primary px-3" disabled={busy}><Send size={18} /></button></form></section></div></>
}

function NotificationsPage() {
  const { items, unreadCount, markRead, markAllRead } = useNotifications(true)
  return <><PageHeader title="Notifications" subtitle={`${unreadCount} unread`} action={<button className="btn-secondary" onClick={markAllRead}>Mark all read</button>} /><div className="card divide-y">{items.length ? items.map(n => <button key={n.id} onClick={() => markRead(n.id)} className={`flex w-full gap-3 p-4 text-left ${n.is_read ? '' : 'bg-navy-50/40'}`}><div className={`mt-1 h-2 w-2 shrink-0 rounded-full ${n.is_read ? 'bg-slate-300' : 'bg-navy-600'}`} /><div><p className="text-sm font-semibold">{n.title}</p><p className="mt-1 text-sm text-slate-600">{n.message}</p><p className="mt-2 text-xs text-slate-400">{formatDate(n.created_at)}</p></div></button>) : <p className="p-10 text-center text-sm text-slate-500">No notifications.</p>}</div></>
}

function ProfilePage() {
  const { user, refreshUser } = useAuth()
  const [busy, setBusy] = useState(false)
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault(); setBusy(true)
    const f = new FormData(e.currentTarget)
    await api.patch('/auth/me', { full_name: f.get('full_name'), phone_number: f.get('phone_number') || null })
    await refreshUser(); setBusy(false)
  }
  if (!user) return null
  return <><PageHeader title="My profile" subtitle="Manage your account information" /><form onSubmit={save} className="card max-w-2xl p-6"><div className="grid gap-5 sm:grid-cols-2"><Field label="Full name" name="full_name" required /><Field label="Phone number" name="phone_number" /><div><span className="label-text">Email</span><input className="input-field" value={user.email} disabled /></div><div><span className="label-text">Student ID</span><input className="input-field" value={user.prn || '-'} disabled /></div></div><button className="btn-primary mt-6" disabled={busy}>Save profile</button></form></>
}

function AdminPortal() {
  const items: NavItem[] = [
    { label: 'Dashboard', path: '/admin', icon: LayoutDashboard },
    { label: 'All Complaints', path: '/admin/complaints', icon: ClipboardList },
    { label: 'Departments', path: '/admin/departments', icon: Building2 },
    { label: 'Staff Management', path: '/admin/staff', icon: Users },
    { label: 'Analytics & Reports', path: '/admin/analytics', icon: BarChart3 },
    { label: 'AI Assistant', path: '/admin/ai', icon: MessageSquareText },
    { label: 'Notifications', path: '/admin/notifications', icon: Bell },
  ]
  return <Shell title="College Administration" items={items}><Routes><Route index element={<AdminDashboard />} /><Route path="complaints" element={<AdminComplaints />} /><Route path="complaints/:id" element={<ComplaintDetailPage />} /><Route path="departments" element={<DepartmentsPage />} /><Route path="staff" element={<StaffManagementPage />} /><Route path="analytics" element={<AdminAnalytics />} /><Route path="ai" element={<AIChat mode="admin" />} /><Route path="notifications" element={<NotificationsPage />} /><Route path="*" element={<Navigate to="/admin" replace />} /></Routes></Shell>
}

function AdminDashboard() {
  const [data, setData] = useState<AdminDashboardData | null>(null)
  const navigate = useNavigate()
  useEffect(() => { api.get<AdminDashboardData>('/admin/dashboard').then(setData).catch(() => setData(null)) }, [])
  if (!data) return <div className="card h-64 animate-pulse bg-slate-100" />
  return <><PageHeader title="Administration dashboard" subtitle="Real-time complaint operations" /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><StatCard label="Total complaints" value={data.total_complaints} icon={ClipboardList} /><StatCard label="Registered today" value={data.registered_today} icon={FileText} /><StatCard label="In progress" value={data.in_progress} icon={BarChart3} tone="blue" /><StatCard label="Resolved" value={data.resolved} icon={ShieldCheck} tone="green" /><StatCard label="High priority" value={data.high_priority} icon={AlertTriangle} tone="red" /><StatCard label="Overdue" value={data.overdue} icon={AlertTriangle} tone="amber" /><StatCard label="Pending" value={data.pending} icon={Bell} tone="amber" /><StatCard label="Under review" value={data.under_review} icon={Search} /></div><div className="mt-6 grid gap-6 lg:grid-cols-2"><ChartCard title="Daily trends" data={data.daily_trends} dataKey="submitted" name="Submitted" /><ChartCard title="Category distribution" data={data.category_distribution} dataKey="count" name="Complaints" /></div><div className="mt-8"><h2 className="mb-3 font-bold">Recent complaints</h2><ComplaintTable items={data.recent_complaints} onOpen={id => navigate(`/admin/complaints/${id}`)} /></div></>
}

function ChartCard({ title, data, dataKey, name }: { title: string; data: any[]; dataKey: string; name: string }) {
  return <div className="card p-5"><h3 className="mb-4 text-sm font-bold">{title}</h3><div className="h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={data}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" hide={title === 'Daily trends'} tick={{ fontSize: 11 }} /><XAxis dataKey="date" hide={title !== 'Daily trends'} tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} /><Tooltip /><Bar dataKey={dataKey} name={name} fill="#18337a" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div></div>
}

function AdminComplaints() {
  const [data, setData] = useState<PaginatedResponse<ComplaintSummary> | null>(null)
  const [search, setSearch] = useState('')
  const [preset, setPreset] = useState('')
  const [identity, setIdentity] = useState('')
  const navigate = useNavigate()
  async function load() {
    const p = new URLSearchParams({ page: '1', page_size: '30' })
    if (search) p.set('search', search)
    if (preset) p.set('date_preset', preset)
    if (identity) p.set('identity_filter', identity)
    setData(await api.get<PaginatedResponse<ComplaintSummary>>(`/admin/complaints?${p}`))
  }
  useEffect(() => { load() }, [])
  return <><PageHeader title="All complaints" subtitle="Filter and manage authorized complaint records" /><div className="card mb-4 grid gap-3 p-4 sm:grid-cols-[1fr_180px_180px_auto]"><label className="relative"><Search className="absolute left-3 top-2.5 text-slate-400" size={17} /><input value={search} onChange={e => setSearch(e.target.value)} className="input-field pl-9" placeholder="ID, title, location, or authorized PRN" /></label><select value={preset} onChange={e => setPreset(e.target.value)} className="input-field"><option value="">All dates</option><option value="today">Today</option><option value="yesterday">Yesterday</option></select><select value={identity} onChange={e => setIdentity(e.target.value)} className="input-field"><option value="">All identities</option><option value="protected">Identity protected</option><option value="shared">Identity shared</option></select><button className="btn-secondary" onClick={load}>Apply</button></div>{data ? <ComplaintTable items={data.items} onOpen={id => navigate(`/admin/complaints/${id}`)} /> : <div className="card h-64 animate-pulse bg-slate-100" />}</>
}

function DepartmentsPage() {
  const [rows, setRows] = useState<{ id: string; name: string; code: string }[]>([])
  useEffect(() => { api.get<{ id: string; name: string; code: string }[]>('/admin/departments').then(setRows) }, [])
  return <><PageHeader title="Departments" subtitle="College department directory" /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{rows.map(d => <div key={d.id} className="card p-5"><Building2 className="text-navy-700" /><p className="mt-3 font-bold">{d.name}</p><p className="mt-1 text-xs text-slate-500">{d.code}</p></div>)}</div></>
}

function StaffManagementPage() {
  const [rows, setRows] = useState<any[]>([])
  async function load() { setRows(await api.get<any[]>('/admin/staff')) }
  useEffect(() => { load() }, [])
  return <><PageHeader title="Staff management" subtitle="Department staff accounts" /><div className="card overflow-hidden"><div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-50 text-xs uppercase text-slate-500"><tr><th className="px-4 py-3">Staff</th><th className="px-4 py-3">Email</th><th className="px-4 py-3">Status</th></tr></thead><tbody className="divide-y">{rows.map(r => <tr key={r.id}><td className="px-4 py-3 font-medium">{r.full_name}</td><td className="px-4 py-3 text-slate-600">{r.email}</td><td className="px-4 py-3">{r.is_active ? 'Active' : 'Inactive'}</td></tr>)}</tbody></table></div></div></>
}

function AdminAnalytics() {
  const [report, setReport] = useState<{ report: string } | null>(null)
  useEffect(() => { api.get<{ report: string }>('/admin/ai-insights/daily-report').then(setReport).catch(() => setReport({ report: 'No authorized report is available.' })) }, [])
  return <><PageHeader title="Analytics & reports" subtitle="Database-backed operational intelligence" /><div className="card p-6"><h2 className="font-bold">Daily intelligence report</h2><p className="mt-4 whitespace-pre-wrap text-sm leading-7 text-slate-600">{report?.report || 'Loading report…'}</p></div></>
}

function StaffPortal() {
  const items: NavItem[] = [
    { label: 'Dashboard', path: '/staff', icon: LayoutDashboard },
    { label: 'Assigned Complaints', path: '/staff/complaints', icon: ClipboardList },
    { label: 'Notifications', path: '/staff/notifications', icon: Bell },
    { label: 'Profile', path: '/staff/profile', icon: UserRound },
  ]
  return <Shell title="Department Staff" items={items}><Routes><Route index element={<StaffDashboard />} /><Route path="complaints" element={<StaffComplaints />} /><Route path="complaints/:id" element={<ComplaintDetailPage />} /><Route path="notifications" element={<NotificationsPage />} /><Route path="profile" element={<ProfilePage />} /><Route path="*" element={<Navigate to="/staff" replace />} /></Routes></Shell>
}

function StaffDashboard() {
  const [data, setData] = useState<StaffDashboardData | null>(null)
  const navigate = useNavigate()
  useEffect(() => { api.get<StaffDashboardData>('/staff/dashboard').then(setData).catch(() => setData(null)) }, [])
  if (!data) return <div className="card h-64 animate-pulse bg-slate-100" />
  return <><PageHeader title="Staff dashboard" subtitle="Complaints assigned to you or your department" /><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5"><StatCard label="Assigned" value={data.assigned} icon={ClipboardList} /><StatCard label="In progress" value={data.in_progress} icon={BarChart3} /><StatCard label="Waiting" value={data.waiting_for_student} icon={Bell} tone="amber" /><StatCard label="Resolved" value={data.resolved} icon={ShieldCheck} tone="green" /><StatCard label="Reopened" value={data.reopened} icon={AlertTriangle} tone="red" /></div><div className="mt-8"><h2 className="mb-3 font-bold">Recent work</h2><ComplaintTable items={data.recent_complaints} onOpen={id => navigate(`/staff/complaints/${id}`)} /></div></>
}

function StaffComplaints() {
  const [data, setData] = useState<PaginatedResponse<ComplaintSummary> | null>(null)
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const navigate = useNavigate()
  async function load() {
    const p = new URLSearchParams({ page: '1', page_size: '30' })
    if (search) p.set('search', search)
    if (status) p.set('status', status)
    setData(await api.get<PaginatedResponse<ComplaintSummary>>(`/staff/complaints?${p}`))
  }
  useEffect(() => { load() }, [])
  return <><PageHeader title="Assigned complaints" subtitle="Work only on cases assigned to you or your department" /><div className="card mb-4 grid gap-3 p-4 sm:grid-cols-[1fr_180px_auto]"><input value={search} onChange={e => setSearch(e.target.value)} className="input-field" placeholder="Search ID, title, or location" /><select value={status} onChange={e => setStatus(e.target.value)} className="input-field"><option value="">All statuses</option><option>Assigned</option><option>In Progress</option><option>Waiting for Student</option><option>Resolved</option></select><button className="btn-secondary" onClick={load}>Apply</button></div>{data ? <ComplaintTable items={data.items} onOpen={id => navigate(`/staff/complaints/${id}`)} /> : <div className="card h-64 animate-pulse bg-slate-100" />}</>
}

export default App
