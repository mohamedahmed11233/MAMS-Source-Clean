import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { defineComponent } from 'vue'
import { api } from '../services/api'
import { useFolderPolling } from '../services/folderPage'
import { useAuthStore } from '../stores/auth'
import FolderDetailView from '../views/FolderDetailView.vue'

vi.mock('../services/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn() },
  setCsrfToken: vi.fn(),
}))
const paginated = (results, extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
const item = id => ({ id, original_filename: `WF-TEST-${id}.jpg`, size_bytes: 300, media_type: 'image', preview_url: `/api/assets/${id}/preview/`, processing_status: 'ready' })
const list = Array.from({ length: 25 }, (_, index) => item(index + 1))
const endpoint = 'occurrences/2/'
let wrappers, pinia, header, library

beforeEach(() => {
  vi.resetAllMocks()
  wrappers = []; pinia = createPinia(); setActivePinia(pinia)
  useAuthStore().user = { id: 9, role: 'editor' }
  header = { id: 2, title: 'WF-TEST مجلد', starts_at: '2026-12-06T08:00:00Z', asset_count: 25, can_edit_assets: true, production_status: 'planned' }
  library = params => {
    if (params.q) return paginated([])
    return params.page === 2 ? paginated(list.slice(24), { count: 25, previous: 'prev' })
      : paginated(list.slice(0, params.page_size), { count: 25, next: params.page_size === 24 ? 'next' : null })
  }
  api.get.mockImplementation(async (url, { params } = {}) => {
    if (url === 'projects/1/') return { data: { name: 'WF-TEST مشروع' } }
    if (url === endpoint) return { data: { ...header } }
    if (url === 'occurrences/') return paginated([header])
    if (url === endpoint + 'asset-counts/') return { data: { total: 25, images: 25, videos: 0, processing: 0 } }
    if (url === 'assets/') return library(params)
    if (url === 'projects/1/workflow/') return { data: { latest_approved_version: null } }
    return paginated([])
  })
  api.post.mockResolvedValue({ data: {} })
  api.delete.mockResolvedValue({ data: {} })
  api.patch.mockResolvedValue({ data: {} })
})

afterEach(() => { wrappers.forEach(wrapper => wrapper.unmount()); vi.useRealTimers(); vi.restoreAllMocks() })

async function render(query = '') {
  const routes = [
    { path: '/projects/:projectId/folders/:occurrenceId', name: 'folder-detail', component: FolderDetailView },
    { path: '/projects/:id/workflow', name: 'project-workflow', component: { template: '<div />' } },
    { path: '/workflows', component: { template: '<div />' } },
    { path: '/assets/:id', component: { template: '<div />' } },
  ]
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/projects/1/folders/2' + query)
  const wrapper = mount(FolderDetailView, { attachTo: document.body, global: { plugins: [router, pinia], stubs: { MediaUpload: true, OccurrenceReferences: true } } })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}
const findButton = (wrapper, text) => wrapper.findAll('button').find(button => button.text().trim() === text)

describe('dedicated folder', () => {
  it('uses server scope and filters, reflects URL changes and keeps whole-folder counters', async () => {
    const { wrapper, router } = await render()
    expect(wrapper.findAll('.folder-asset')).toHaveLength(24)
    const search = wrapper.get('input[aria-label="بحث داخل المجلد"]')
    await search.setValue('غير موجود')
    await search.trigger('keydown.enter')
    await flushPromises()
    expect(router.currentRoute.value.query.q).toBe('غير موجود')
    expect(wrapper.text()).toContain('مفيش ملفات مطابقة')
    expect(wrapper.get('.folder-counts').text()).toContain('٢٥ ملف')
    await findButton(wrapper, 'فيديو').trigger('click')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('assets/', { params: { q: 'غير موجود', project: 1, occurrence: 2, media_type: 'video', ordering: 'newest', page: 1, page_size: 24 } })
  })

  it('crosses pages in the full-screen viewer using RTL keyboard navigation', async () => {
    const { wrapper, router } = await render()
    await wrapper.findAll('.folder-card-open')[23].trigger('click')
    await flushPromises()
    const dialog = document.querySelector('.folder-viewer')
    expect(dialog.textContent).toContain('WF-TEST-24.jpg')
    dialog.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }))
    await flushPromises()
    expect(dialog.textContent).toContain('WF-TEST-25.jpg')
    expect(router.currentRoute.value.query.page).toBe('2')
    expect(api.get.mock.calls.filter(([path, config]) => path === 'assets/' && config.params.page === 2)).toHaveLength(1)
    dialog.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    await flushPromises()
    expect(document.querySelector('.folder-viewer')).toBeNull()
  })

  it('carries selected files into the existing version form', async () => {
    const { wrapper, router } = await render()
    await wrapper.get('input[aria-label="تحديد WF-TEST-1.jpg"]').setValue(true)
    await findButton(wrapper, 'استخدام كمصادر لنسخة جديدة').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.tab).toBe('versions')
    expect(wrapper.get('.project-version-form').element.open).toBe(true)
    expect(wrapper.get('.project-version-form').text()).toContain('WF-TEST-1.jpg')
  })

  it('reports unlink success and failure by asset and preserves the unsuccessful selection', async () => {
    api.delete.mockResolvedValueOnce({}).mockRejectedValueOnce({ response: { status: 403 } })
    const { wrapper } = await render()
    for (const id of [1, 2]) await wrapper.get(`input[aria-label="تحديد WF-TEST-${id}.jpg"]`).setValue(true)
    await findButton(wrapper, 'إلغاء الربط عن المجلد').trigger('click')
    const dialog = document.querySelector('.folder-confirm')
    expect(dialog.textContent).toContain('الملفات نفسها تظل محفوظة')
    dialog.querySelector('.folder-danger').click()
    await flushPromises()
    expect(api.delete.mock.calls.map(([url]) => url)).toEqual([endpoint + 'asset-links/1/', endpoint + 'asset-links/2/'])
    expect(wrapper.get('.folder-unlink-results').text()).toContain('حسابك لا يملك صلاحية')
    expect(wrapper.get('input[aria-label="تحديد WF-TEST-2.jpg"]').element.checked).toBe(true)
  })

  it('reloads the stage after a 409 without discarding other sections', async () => {
    api.post.mockImplementationOnce(async () => {
      header.production_status = 'editing'
      throw { response: { status: 409 } }
    })
    const { wrapper } = await render()
    await findButton(wrapper, '٢تم التصوير').trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('projects/1/production/', { occurrence: 2, expected_status: 'planned', status: 'filmed' })
    expect(wrapper.get('[aria-current="step"]').text()).toContain('في المونتاج')
    expect(wrapper.get('.folder-error').text()).toContain('409')
    expect(wrapper.findAll('.folder-asset')).toHaveLength(24)
  })

  it('isolates a failed list request and retries only that region', async () => {
    let fail = true
    const fallback = library
    library = params => { if (fail) throw { response: { status: 503 } }; return fallback(params) }
    const { wrapper } = await render()
    expect(wrapper.get('h1').text()).toBe('WF-TEST مجلد')
    expect(wrapper.get('.folder-counts').text()).toContain('٢٥ ملف')
    expect(wrapper.get('.folder-results [role=alert]').text()).toContain('/api/assets/ · 503')
    api.get.mockClear()
    fail = false
    await wrapper.get('.folder-results .folder-error button').trigger('click')
    await flushPromises()
    expect(api.get.mock.calls.map(([url]) => url)).toEqual(['assets/'])
    expect(wrapper.findAll('.folder-asset')).toHaveLength(24)
  })

  it('preserves the stored timestamp when the folder date input is untouched', async () => {
    header.starts_at = '2026-12-06T08:00:52.347Z'
    const { wrapper } = await render()
    await findButton(wrapper, 'تعديل المجلد').trigger('click')
    const form = wrapper.get('form[aria-label="تعديل المجلد"]')
    await form.get('input').setValue('WF-TEST معدل')
    await form.trigger('submit')
    await flushPromises()
    expect(api.patch).toHaveBeenCalledWith(endpoint, { title: 'WF-TEST معدل', notes: '' })
  })

  it('does not show editing or selection to viewers even when a stale header says editable', async () => {
    useAuthStore().user = { id: 9, role: 'viewer' }
    const { wrapper } = await render()
    expect(wrapper.findComponent({ name: 'MediaUpload' }).exists()).toBe(false)
    expect(wrapper.find('.folder-card-check').exists()).toBe(false)
    expect(wrapper.find('.folder-menu').exists()).toBe(false)
    expect(wrapper.findAll('.folder-stages button').every(button => button.element.disabled)).toBe(true)
    expect(wrapper.text()).not.toContain('أرشفة')
  })
})

it('deduplicates pending ids, backs off after failure, and caps polling requests', async () => {
  vi.useFakeTimers()
  vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
  const refresh = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(undefined)
  const wrapper = mount(defineComponent({ setup() { useFolderPolling(() => [3, 3, 4], refresh, { maxRequests: 3, maxPerRound: 2 }); return () => null } }))
  wrappers.push(wrapper)
  await vi.advanceTimersByTimeAsync(3000)
  expect(refresh.mock.calls[0][0]).toEqual([3, 4])
  await vi.advanceTimersByTimeAsync(5999)
  expect(refresh).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(1)
  expect(refresh.mock.calls[1][0]).toEqual([3])
  await vi.advanceTimersByTimeAsync(60000)
  expect(refresh).toHaveBeenCalledTimes(2)
})
