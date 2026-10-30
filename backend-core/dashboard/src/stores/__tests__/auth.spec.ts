import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const post = vi.fn()
const patch = vi.fn()

vi.mock('src/services/api', () => ({
  apiClient: {
    post: (...args: unknown[]) => post(...args),
    patch: (...args: unknown[]) => patch(...args)
  }
}))

const ada = {
  id: 2, name: 'Ada Lovelace', email: 'ada@example.com', handle: 'ada', permissions: [],
  confirmed: true, last_login: null, created_at: null
}

async function freshStore() {
  const { useAuthStore } = await import('../auth')
  return useAuthStore()
}

describe('auth store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    post.mockReset(); patch.mockReset()
    localStorage.clear()
  })

  it('signs in with a lower-cased email and keeps the token', async () => {
    post.mockResolvedValue({ token: 't1', user: ada })
    const auth = await freshStore()
    await auth.signin(' Ada@Example.com ', 'secret123')
    expect(post).toHaveBeenCalledWith('/auth/signin', { email: 'ada@example.com', password: 'secret123' })
    expect(auth.user?.name).toBe('Ada Lovelace')
    expect(auth.fullName).toBe('Ada Lovelace')
    expect(localStorage.getItem('auth_token')).toBe('t1')
  })

  it('renews a stored token once per page load and forgets one that expired', async () => {
    localStorage.setItem('auth_token', 'old')
    post.mockResolvedValueOnce({ token: 'new', user: ada })
    let auth = await freshStore()
    expect(await auth.ensureLoginUser()).toBe(true)
    expect(post).toHaveBeenCalledWith('/auth/renew', { token: 'old' })
    expect(localStorage.getItem('auth_token')).toBe('new')
    expect(await auth.ensureLoginUser()).toBe(true)
    expect(post).toHaveBeenCalledTimes(1)

    setActivePinia(createPinia())
    post.mockRejectedValueOnce(new Error('401'))
    auth = await freshStore()
    expect(await auth.ensureLoginUser()).toBe(false)
    expect(localStorage.getItem('auth_token')).toBeNull()
  })

  it('has nothing to renew without a token, and sign-out forgets it', async () => {
    const auth = await freshStore()
    expect(await auth.ensureLoginUser()).toBe(false)
    expect(post).not.toHaveBeenCalled()
    auth.setSignedIn({ token: 't', user: { ...ada, permissions: ['admin'] } })
    expect(auth.isAdmin).toBe(true)
    auth.logout()
    expect(auth.user).toBeNull()
    expect(localStorage.getItem('auth_token')).toBeNull()
  })

  it('asks for the login email and sets a new password', async () => {
    post.mockResolvedValue({ sent: true })
    patch.mockResolvedValue(ada)
    const auth = await freshStore()
    await auth.sendConfirmEmail('ADA@example.com')
    expect(post).toHaveBeenCalledWith('/auth/send-login-email', { email: 'ada@example.com' })
    await auth.updateUser({ password: 'a new password' })
    expect(patch).toHaveBeenCalledWith('/auth/me', { password: 'a new password' })
  })
})
