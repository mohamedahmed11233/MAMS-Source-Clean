import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAuthStore } from '../stores/auth'
import { api, setCsrfToken } from '../services/api'
import { authGuard, safeRedirect } from '../router'

vi.mock('../services/api', () => ({
  api: { get: vi.fn(), post: vi.fn() }, setCsrfToken: vi.fn(),
}))
beforeEach(() => { vi.resetAllMocks(); setActivePinia(createPinia()) })
const user = { id: 1, username: 'editor', role: 'editor' }

describe('session and authentication store', () => {
  it('restores the current session and caches the result', async () => {
    api.get.mockResolvedValue({ data: { user, csrfToken: 'csrf' } })
    const auth = useAuthStore()
    await auth.restore(); await auth.restore()
    expect(auth.user).toEqual(user)
    expect(setCsrfToken).toHaveBeenCalledWith('csrf')
    expect(api.get).toHaveBeenCalledOnce()
  })
  it('deduplicates simultaneous restoration', async () => {
    let resolve
    api.get.mockReturnValue(new Promise(r => { resolve = r }))
    const auth = useAuthStore()
    const first = auth.restore(), second = auth.restore()
    resolve({ data: { user, csrfToken: 'csrf' } })
    await Promise.all([first, second])
    expect(api.get).toHaveBeenCalledOnce()
  })
  it('handles unavailable backend without inventing an account', async () => {
    api.get.mockRejectedValue(new Error('offline'))
    const auth = useAuthStore()
    await auth.restore()
    expect(auth.user).toBeNull()
    expect(auth.unavailable).toBe(true)
  })
  it('logs in with rotated CSRF and logs out', async () => {
    api.get.mockResolvedValue({ data: { csrfToken: 'initial' } })
    api.post.mockResolvedValue({ data: { user, csrfToken: 'rotated' } })
    const auth = useAuthStore()
    await auth.login('editor', 'secret')
    expect(api.post).toHaveBeenCalledWith('auth/login/', { username: 'editor', password: 'secret' })
    expect(setCsrfToken).toHaveBeenLastCalledWith('rotated')
    expect(auth.user).toEqual(user)
    await auth.logout()
    expect(auth.user).toBeNull()
    expect(setCsrfToken).toHaveBeenLastCalledWith(null)
  })
  it.each([400, 403, 429, 500])('shows an Arabic login error for HTTP %s', async status => {
    api.get.mockResolvedValue({ data: { csrfToken: 'initial' } })
    api.post.mockRejectedValue({ response: { status } })
    const auth = useAuthStore()
    await expect(auth.login('editor', 'wrong')).rejects.toBeTruthy()
    expect(auth.error).toMatch(/[\u0600-\u06ff]/)
    expect(auth.busy).toBe(false)
    expect(auth.user).toBeNull()
  })
  it('does not pretend logout succeeded after a network failure', async () => {
    const auth = useAuthStore(); auth.user = user
    api.post.mockRejectedValue(new Error('offline'))
    await expect(auth.logout()).rejects.toThrow()
    expect(auth.user).toEqual(user)
    expect(auth.error).toBeTruthy()
  })
  it('treats an already expired session as logged out', async () => {
    const auth = useAuthStore(); auth.user = user
    api.post.mockRejectedValue({ response: { data: { code: 'not_authenticated' } } })
    await auth.logout()
    expect(auth.user).toBeNull()
    expect(auth.error).toBe('')
  })
})

describe('navigation guards', () => {
  it('redirects anonymous users with an internal return path', async () => {
    api.get.mockResolvedValue({ data: { user: null, csrfToken: 'csrf' } })
    expect(await authGuard({ meta: { requiresAuth: true }, fullPath: '/profile' }))
      .toEqual({ name: 'login', query: { redirect: '/profile' } })
  })
  it('rejects an editor on user administration routes', async () => {
    const auth = useAuthStore(); auth.user = user; auth.hydrated = true
    expect(await authGuard({ meta: { requiresAuth: true, administrator: true } })).toEqual({ name: 'profile' })
  })
  it('allows administrators and public routes', async () => {
    const auth = useAuthStore(); auth.user = { ...user, role: 'administrator' }; auth.hydrated = true
    expect(await authGuard({ meta: { requiresAuth: true, administrator: true } })).toBe(true)
    expect(await authGuard({ meta: {} })).toBe(true)
  })
  it.each(['https://evil.example', '//evil.example', '/\\evil', '/login', null])('rejects unsafe redirect %s', value => {
    expect(safeRedirect(value)).toBe('/profile')
  })
  it('preserves a local return path', () => { expect(safeRedirect('/users?page=2')).toBe('/users?page=2') })
})
