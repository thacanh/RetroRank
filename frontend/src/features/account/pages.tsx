import { useMutation, useQueryClient } from '@tanstack/react-query'
import { KeyRound, LogOut, Shield, UserRound } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, readableError } from '@/api/client'
import { useCurrentUser } from '@/app/shell'
import { Feedback, Field, PageHeading } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { sessionKey, useLogout, useSetSession } from '@/features/auth/queries'
import { firstErrors, formValues, passwordInput, profileInput } from '@/features/auth/validation'

export function AccountPage() {
  const user = useCurrentUser()
  const cache = useQueryClient()
  const logout = useLogout()
  const [fieldError, setFieldError] = useState<string>()
  const update = useMutation({
    mutationFn: async (body: { display_name: string }) => (await api.PATCH('/api/v1/users/me', { body })).data!,
    onSuccess: current => {
      cache.setQueryData(sessionKey, current)
      void cache.invalidateQueries({ queryKey: sessionKey })
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    update.reset()
    const result = profileInput.safeParse(formValues(event.currentTarget))
    setFieldError(result.success ? undefined : result.error.issues[0]?.message)
    if (result.success) update.mutate(result.data)
  }

  return <>
    <PageHeading caption="Tài khoản" title="Hồ sơ cá nhân" description="Quản lý thông tin hiển thị và các phiên đăng nhập." />
    <div className="settings-grid">
      <section className="panel panel-padded">
        <div className="panel-heading"><span className="square-icon"><UserRound /></span><div><h2>Thông tin cá nhân</h2><p>Tên hiển thị của bạn trên RetroRank.</p></div></div>
        <form key={user.display_name} className="form-stack" noValidate onSubmit={submit}>
          <Field id="email" label="Email"><Input id="email" value={user.email} readOnly /></Field>
          <Field id="display_name" label="Tên hiển thị" error={fieldError}><Input id="display_name" name="display_name" defaultValue={user.display_name} autoComplete="name" aria-invalid={!!fieldError} aria-describedby={fieldError ? 'display_name-error' : undefined} /></Field>
          {update.isError && <Feedback>{readableError(update.error)}</Feedback>}
          {update.isSuccess && <Feedback success>Đã cập nhật hồ sơ.</Feedback>}
          <Button type="submit" disabled={update.isPending}>{update.isPending ? 'Đang lưu…' : 'Lưu thay đổi'}</Button>
        </form>
      </section>
      <section className="panel panel-padded security-panel">
        <div className="panel-heading"><span className="square-icon"><Shield /></span><div><h2>Bảo mật</h2><Badge tone="blue">{user.role === 'ADMIN' ? 'Quản trị viên' : 'Người dùng'}</Badge></div></div>
        <div className="security-action"><h3>Mật khẩu</h3><p>Các phiên hiện tại sẽ bị thu hồi sau khi đổi mật khẩu.</p><Button asChild variant="outline"><Link to="/account/password"><KeyRound />Đổi mật khẩu</Link></Button></div>
        <div className="security-action"><h3>Phiên đăng nhập</h3><p>Đăng xuất khỏi mọi thiết bị, gồm thiết bị này.</p><Button variant="outline" disabled={logout.isPending} onClick={() => logout.mutate(true)}><LogOut />Đăng xuất tất cả phiên</Button></div>
        {logout.isError && <Feedback>{readableError(logout.error)}</Feedback>}
      </section>
    </div>
  </>
}

export function ChangePasswordPage() {
  const setSession = useSetSession()
  const [errors, setErrors] = useState<Record<string, string>>({})
  const change = useMutation({
    mutationFn: async (body: { current_password: string; new_password: string }) => api.POST('/api/v1/users/me/change-password', { body }),
    gcTime: 0,
    onSuccess: () => setSession(null, 'Đã đổi mật khẩu. Hãy đăng nhập lại.'),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    change.reset()
    const result = passwordInput.safeParse(formValues(event.currentTarget))
    setErrors(result.success ? {} : firstErrors(result.error.issues))
    if (result.success) change.mutate(result.data)
  }

  return <>
    <PageHeading caption="Bảo mật tài khoản" title="Đổi mật khẩu" description="Bạn sẽ đăng nhập lại sau khi lưu mật khẩu mới." />
    <section className="panel panel-padded narrow-panel">
      <form className="form-stack" noValidate onSubmit={submit}>
        <Field id="current_password" label="Mật khẩu hiện tại" error={errors.current_password}><Input id="current_password" name="current_password" type="password" autoComplete="current-password" aria-invalid={!!errors.current_password} aria-describedby={errors.current_password ? 'current_password-error' : undefined} required /></Field>
        <Field id="new_password" label="Mật khẩu mới" error={errors.new_password}><Input id="new_password" name="new_password" type="password" autoComplete="new-password" aria-invalid={!!errors.new_password} aria-describedby={errors.new_password ? 'new_password-error' : 'password-hint'} required /><p id="password-hint" className="field-hint">Dùng từ 12 đến 128 ký tự.</p></Field>
        {change.isError && <Feedback>{readableError(change.error)}</Feedback>}
        <div className="button-row"><Button type="submit" disabled={change.isPending}>Lưu mật khẩu mới</Button><Button asChild variant="outline"><Link to="/account">Quay lại hồ sơ</Link></Button></div>
      </form>
    </section>
  </>
}
