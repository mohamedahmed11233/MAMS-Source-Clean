import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, setCsrfToken, setSessionExpiredHandler } from '../services/api'

const originalAdapter = api.defaults.adapter
afterEach(() => { api.defaults.adapter = originalAdapter; setCsrfToken(null); setSessionExpiredHandler(() => {}) })

describe('session HTTP client', () => {
  it('fetches CSRF for unsafe methods and sends it only as a header', async () => {
    setCsrfToken(null)
    const requests = []
    api.defaults.adapter = async config => {
      requests.push(config)
      return { data: config.method === 'get' ? { csrfToken: 'masked-token' } : {}, status: 200, headers: {}, config }
    }
    await api.post('auth/login/', { username: 'editor', password: 'private' })
    expect(requests.map(request => request.url)).toEqual(['auth/session/', 'auth/login/'])
    expect(requests[1].headers['X-CSRFToken']).toBe('masked-token')
    expect(requests[1].withCredentials).toBe(true)
  })
  it('clears expired authentication without treating permission failures as logout', async () => {
    const expired = vi.fn()
    setSessionExpiredHandler(expired)
    api.defaults.adapter = async () => { throw { response: { status: 403, data: { code: 'permission_denied' } } } }
    await expect(api.get('users/')).rejects.toBeTruthy()
    expect(expired).not.toHaveBeenCalled()
    api.defaults.adapter = async () => { throw { response: { status: 403, data: { code: 'not_authenticated' } } } }
    await expect(api.get('auth/profile/')).rejects.toBeTruthy()
    expect(expired).toHaveBeenCalledOnce()
  })
})
