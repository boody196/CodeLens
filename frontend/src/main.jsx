import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, homeFor, useAuth } from './auth'
import { Layout, Loading, RequireRole } from './components'
import { Audit, Monitoring, Outbox, Settings, Stats, Users } from './pages/Admin'
import { ForgotPassword, Login, Register, ResetPassword } from './pages/Auth'
import { Notifications, Profile, SubmissionPage } from './pages/Shared'
import { AssignmentEditor, Catalog, CourseManage, PairView, ReReviews, SimilarityPage, StaffHome, SubmissionsReview } from './pages/Staff'
import { AssignmentPage, CoursePage, MySubmissions, Progress, StudentHome } from './pages/Student'
import './styles.css'

const S = ['student'], T = ['instructor', 'admin'], A = ['admin']

function Root() {
  const { user, loading } = useAuth()
  if (loading) return <Loading />
  return <Navigate to={user ? homeFor(user.role) : '/login'} replace />
}

function App() {
  const { loading } = useAuth()
  if (loading) return <Loading />
  return (
    <Routes>
      <Route path="/" element={<Root />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route element={<Layout />}>
        {/* Student */}
        <Route path="/home" element={<RequireRole roles={S}><StudentHome /></RequireRole>} />
        <Route path="/courses/:id" element={<RequireRole roles={S}><CoursePage /></RequireRole>} />
        <Route path="/assignments/:id" element={<RequireRole roles={S}><AssignmentPage /></RequireRole>} />
        <Route path="/submissions" element={<RequireRole roles={S}><MySubmissions /></RequireRole>} />
        <Route path="/progress" element={<RequireRole roles={S}><Progress /></RequireRole>} />
        {/* Instructor / TA */}
        <Route path="/staff" element={<RequireRole roles={T}><StaffHome /></RequireRole>} />
        <Route path="/staff/courses/:id" element={<RequireRole roles={T}><CourseManage /></RequireRole>} />
        <Route path="/staff/assignments/:id" element={<RequireRole roles={T}><AssignmentEditor /></RequireRole>} />
        <Route path="/staff/assignments/:id/submissions" element={<RequireRole roles={T}><SubmissionsReview /></RequireRole>} />
        <Route path="/staff/assignments/:id/similarity" element={<RequireRole roles={T}><SimilarityPage /></RequireRole>} />
        <Route path="/staff/similarity/:id" element={<RequireRole roles={T}><PairView /></RequireRole>} />
        <Route path="/staff/rereviews" element={<RequireRole roles={T}><ReReviews /></RequireRole>} />
        <Route path="/staff/catalog" element={<RequireRole roles={T}><Catalog /></RequireRole>} />
        {/* Admin */}
        <Route path="/admin" element={<RequireRole roles={A}><Users /></RequireRole>} />
        <Route path="/admin/monitoring" element={<RequireRole roles={A}><Monitoring /></RequireRole>} />
        <Route path="/admin/settings" element={<RequireRole roles={A}><Settings /></RequireRole>} />
        <Route path="/admin/audit" element={<RequireRole roles={A}><Audit /></RequireRole>} />
        <Route path="/admin/stats" element={<RequireRole roles={A}><Stats /></RequireRole>} />
        <Route path="/admin/outbox" element={<RequireRole roles={A}><Outbox /></RequireRole>} />
        {/* Everyone */}
        <Route path="/submissions/:id" element={<SubmissionPage />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/profile" element={<Profile />} />
      </Route>
      <Route path="*" element={<Root />} />
    </Routes>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter><AuthProvider><App /></AuthProvider></BrowserRouter>
  </StrictMode>,
)
