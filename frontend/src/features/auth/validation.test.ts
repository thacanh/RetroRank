import { describe, expect, it } from 'vitest'
import { internalRedirect, loginInput, passwordInput, registrationInput } from './validation'

describe('account forms', () => {
  it('validates email and keeps password whitespace', () => {
    expect(loginInput.safeParse({ email: 'invalid', password: 'valid length' }).success).toBe(false)
    const raw = ' secret with spaces '
    expect(loginInput.parse({ email: 'a@example.com', password: raw }).password).toBe(raw)
  })
  it('validates registration and the new password policy', () => {
    expect(registrationInput.safeParse({ email: 'a@example.com', display_name: '', password: 'short' }).success).toBe(false)
    expect(registrationInput.safeParse({ email: 'a@example.com', display_name: ' Việt ', password: '123456789012' }).success).toBe(true)
    expect(passwordInput.safeParse({ current_password: '123456789012', new_password: '123456789012' }).success).toBe(false)
  })
  it('accepts internal routes and rejects external or guest-only destinations', () => {
    expect(internalRedirect('/account?from=email')).toBe('/account?from=email')
    for (const url of ['https://other.example', '//other.example', '/\\other.example', '/login']) {
      expect(internalRedirect(url)).toBe('/')
    }
  })
})
