import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useHealthStore } from '../stores/health'
import { api } from '../services/api'
vi.mock('../services/api', () => ({ api: { get: vi.fn() } }))
beforeEach(() => setActivePinia(createPinia()))

describe('real health API state', () => {
  it('has no invented initial service status', () => {
    expect(useHealthStore().checks).toBeNull()
  })
  it('displays service health and timestamp', async () => {
    api.get.mockResolvedValue({ data: { status: 'ok', checks: { database: 'ok', redis: 'ok' } } })
    const store = useHealthStore()
    await store.refresh()
    expect(api.get).toHaveBeenCalledWith('health/ready/', expect.any(Object))
    expect(store.checks.database).toBe('ok')
    expect(store.checkedAt).toBeTruthy()
    expect(store.loading).toBe(false)
    const validate = api.get.mock.calls.at(-1)[1].validateStatus
    expect(validate(503)).toBe(true)
    expect(validate(500)).toBe(false)
  })
  it('retains degraded dependency results', async () => {
    api.get.mockResolvedValue({ data: { status: 'degraded', checks: { database: 'unavailable', redis: 'ok' } } })
    const store = useHealthStore()
    await store.refresh()
    expect(store.checks.database).toBe('unavailable')
    expect(store.error).toBe('')
  })
  it('clears stale health on network errors and can retry', async () => {
    const store = useHealthStore()
    store.checks = { database: 'ok', redis: 'ok' }
    api.get.mockRejectedValue(new Error('offline'))
    await store.refresh()
    expect(store.checks).toBeNull()
    expect(store.error).toContain('تعذر')
    expect(store.loading).toBe(false)
    api.get.mockResolvedValue({ data: { status: 'ok', checks: { database: 'ok', redis: 'ok' } } })
    await store.refresh()
    expect(store.error).toBe('')
  })
  it('rejects malformed server responses', async () => {
    api.get.mockResolvedValue({ data: '<html>Error</html>' })
    const store = useHealthStore()
    await store.refresh()
    expect(store.error).toBeTruthy()
    expect(store.checks).toBeNull()
  })
  it('avoids concurrent duplicate requests', async () => {
    const store = useHealthStore()
    store.loading = true
    await store.refresh()
    expect(api.get).not.toHaveBeenCalled()
  })
})
