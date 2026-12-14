import { useMutation } from '@tanstack/react-query'
import { ArrowRight, Database, Fingerprint, LockKeyhole } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, Navigate, Outlet, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api, readableError } from '@/api/client'
import { Brand } from '@/app/brand'
import { Feedback, Field, Loading } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { sessionQuery, useSetSession } from './queries'
import { firstErrors, formValues, internalRedirect, loginInput, registrationInput } from './validation'

export function AuthLayout() {
  const session = useQuery(sessionQuery)
  const [params] = useSearchParams()
  if (session.isPending) return <main className="center-state"><Loading>Đang khôi phục phiên…</Loading></main>
  if (session.isError) return <main className="center-state"><Feedback retry={() => void session.refetch()}>{readableError(session.error)}</Feedback></main>
  if (session.data) return <Navigate replace to={internalRedirect(params.get('next'))} />
  return <div className="auth-layout">
    <aside className="auth-aside">
      <Brand linked={false} />
      <div className="auth-story">
        <p className="eyebrow">Nền tảng nghiên cứu</p>
        <h2>Xếp hạng ứng viên tổng hợp ngược</h2>
        <p>Không gian làm việc dành cho phân tích kết quả và đối chiếu bằng chứng thực nghiệm.</p>
        <div className="auth-diagram" aria-hidden="true">
          <span><Fingerprint /></span><i /><span><LockKeyhole /></span><i /><span><Database /></span>
        </div>
      </div>
      <p className="auth-footer"><LockKeyhole size={15} aria-hidden="true" /> Quyền truy cập theo tài khoản</p>
    </aside>
    <main className="auth-content">
      <div className="auth-mobile-brand"><Brand linked={false} /></div>
      <Outlet />
    </main>
  </div>
}

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const setSession = useSetSession()
  const [params] = useSearchParams()
  const [errors, setErrors] = useState<Record<string, string>>({})
  const login = useMutation({
    gcTime: 0,
    mutationFn: async (body: { email: string; password: string }) => (await api.POST('/api/v1/auth/login', { body })).data!,
    onSuccess: ({ user }) => {
      setSession(user)
      navigate(internalRedirect(params.get('next')), { replace: true })
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    login.reset()
    const result = loginInput.safeParse(formValues(event.currentTarget))
    setErrors(result.success ? {} : firstErrors(result.error.issues))
    if (result.success) login.mutate(result.data)
  }

  return <section className="auth-form">
    <div className="auth-heading"><p className="eyebrow">Tài khoản RetroRank</p><h1>Đăng nhập</h1><p>Sử dụng email đã đăng ký để vào không gian làm việc.</p></div>
    {typeof location.state?.notice === 'string' && <Feedback success>{location.state.notice}</Feedback>}
    {login.isError && <Feedback>{readableError(login.error)}</Feedback>}
    <form noValidate onSubmit={submit} className="form-stack">
      <Field id="email" label="Email" error={errors.email}><Input id="email" name="email" type="email" autoComplete="email" placeholder="ten@vidu.vn" aria-invalid={!!errors.email} aria-describedby={errors.email ? 'email-error' : undefined} required /></Field>
      <Field id="password" label="Mật khẩu" error={errors.password}><Input id="password" name="password" type="password" autoComplete="current-password" aria-invalid={!!errors.password} aria-describedby={errors.password ? 'password-error' : undefined} required /></Field>
      <Button type="submit" disabled={login.isPending} className="w-full">{login.isPending ? 'Đang đăng nhập…' : 'Đăng nhập'}<ArrowRight aria-hidden="true" /></Button>
    </form>
    <p className="auth-link">Chưa có tài khoản? <Link to="/register">Đăng ký</Link></p>
  </section>
}

export function RegisterPage() {
  const navigate = useNavigate()
  const [errors, setErrors] = useState<Record<string, string>>({})
  const register = useMutation({
    gcTime: 0,
    mutationFn: async (body: { display_name: string; email: string; password: string }) => api.POST('/api/v1/auth/register', { body }),
    onSuccess: () => navigate('/login', { replace: true, state: { notice: 'Đã tạo tài khoản. Bạn có thể đăng nhập.' } }),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    register.reset()
    const result = registrationInput.safeParse(formValues(event.currentTarget))
    setErrors(result.success ? {} : firstErrors(result.error.issues))
    if (result.success) register.mutate(result.data)
  }

  return <section className="auth-form">
    <div className="auth-heading"><p className="eyebrow">Tài khoản RetroRank</p><h1>Đăng ký</h1><p>Tạo tài khoản để truy cập không gian làm việc của bạn.</p></div>
    {register.isError && <Feedback>{readableError(register.error)}</Feedback>}
    <form noValidate onSubmit={submit} className="form-stack">
      <Field id="display_name" label="Tên hiển thị" error={errors.display_name}><Input id="display_name" name="display_name" autoComplete="name" aria-invalid={!!errors.display_name} aria-describedby={errors.display_name ? 'display_name-error' : undefined} required /></Field>
      <Field id="email" label="Email" error={errors.email}><Input id="email" name="email" type="email" autoComplete="email" aria-invalid={!!errors.email} aria-describedby={errors.email ? 'email-error' : undefined} required /></Field>
      <Field id="password" label="Mật khẩu" error={errors.password}><Input id="password" name="password" type="password" autoComplete="new-password" aria-invalid={!!errors.password} aria-describedby={errors.password ? 'password-error password-hint' : 'password-hint'} required /><p id="password-hint" className="field-hint">Dùng từ 12 đến 128 ký tự.</p></Field>
      <Button type="submit" disabled={register.isPending} className="w-full">{register.isPending ? 'Đang tạo tài khoản…' : 'Tạo tài khoản'}</Button>
    </form>
    <p className="auth-link">Đã có tài khoản? <Link to="/login">Đăng nhập</Link></p>
  </section>
}
