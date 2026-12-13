import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useLibraryStore } from '../stores/library'
import { useAuthStore } from '../stores/auth'
import { authGuard, routes } from '../router'
import LibraryView from '../views/LibraryView.vue'
import AssetDetailView from '../views/AssetDetailView.vue'
import SearchHighlight from '../components/SearchHighlight.vue'
import LibraryLookup from '../components/LibraryLookup.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn() }, setCsrfToken: vi.fn() }))
let pinia
const asset = { id: 4, original_filename: 'رحلة.jpg', media_type: 'image', notes: 'وصف الأصل', category_labels: [{ id: 2, name: 'زيارات' }], tag_labels: [], uploader: { username: 'editor' }, projects: [{ id: 8, name: 'مشروع الزيارة' }], occurrences: [], versions: [], preview_url: '/api/assets/4/preview/', download_url: '/api/assets/4/download/', size_bytes: 1024 }
const listing = (results = [], extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
beforeEach(() => { vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); useAuthStore().user = { role: 'viewer' }; useAuthStore().hydrated = true })
async function render(path = '/library') {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path); await router.isReady()
  const component = path.startsWith('/assets/') ? AssetDetailView : LibraryView
  const wrapper = mount(component, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return { wrapper, router }
}

describe('permission-aware library store', () => {
  it('discards an outdated response after a new search', async () => {
    let resolveOld
    api.get.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve })).mockResolvedValueOnce(listing([asset]))
    const store = useLibraryStore()
    const old = store.load({ q: 'old' })
    await store.load({ q: 'new' })
    resolveOld(listing([{ id: 99 }]))
    await old
    expect(store.assets).toEqual([asset]); expect(store.loading).toBe(false)
  })
  it('clears stale results and reports invalid filters', async () => {
    const store = useLibraryStore(); store.assets = [asset]
    api.get.mockRejectedValue({ response: { status: 400 } })
    await store.load({ date_from: 'invalid' })
    expect(store.assets).toEqual([]); expect(store.count).toBe(0); expect(store.error).toContain('مرشحات')
  })
  it('does not restore results after leaving the library', async () => {
    let resolve
    api.get.mockImplementation(() => new Promise(done => { resolve = done }))
    const store = useLibraryStore(), pending = store.load({})
    store.clear(); resolve(listing([asset])); await pending
    expect(store.assets).toEqual([])
  })
})

describe('library interfaces', () => {
  it('restores URL filters and renders real results in grid/list views', async () => {
    api.get.mockResolvedValue(listing([asset]))
    const { wrapper } = await render('/library?q=رحلة&media_type=image')
    expect(api.get).toHaveBeenCalledWith('assets/', expect.objectContaining({ params: expect.objectContaining({ q: 'رحلة', media_type: 'image' }) }))
    expect(wrapper.get('input[type="search"]').element.value).toBe('رحلة')
    expect(wrapper.get('mark').text()).toBe('رحلة')
    expect(wrapper.find('a[href="/assets/4"]').exists()).toBe(true)
    expect(wrapper.find('a[href="/upload"]').exists()).toBe(false)
    await wrapper.findAll('button').find(button => button.text() === 'قائمة').trigger('click')
    expect(wrapper.get('ul[aria-label="الأصول الإعلامية"]').classes()).toContain('space-y-3')
    wrapper.unmount()
  })
  it('updates URLs and resets pagination on a new search', async () => {
    api.get.mockResolvedValue(listing([asset]))
    const { wrapper, router } = await render('/library?page=3')
    await wrapper.get('input[type="search"]').setValue('مجلد')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query.q).toBe('مجلد')
    expect(router.currentRoute.value.query.page).toBeUndefined()
    expect(api.get.mock.calls.at(-1)[1].params.q).toBe('مجلد')
    wrapper.unmount()
  })
  it('paginates and follows browser back navigation', async () => {
    api.get.mockResolvedValue(listing([asset], { count: 50, next: '/api/assets/?page=2' }))
    const { wrapper, router } = await render()
    await wrapper.findAll('button').find(button => button.text() === 'الصفحة التالية').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.page).toBe('2')
    router.back(); await flushPromises()
    expect(router.currentRoute.value.query.page).toBeUndefined()
    wrapper.unmount()
  })
  it('keeps the project route scoped even with a conflicting query parameter', async () => {
    api.get.mockResolvedValue(listing())
    const { wrapper } = await render('/projects/8/assets?project=999')
    expect(api.get.mock.calls[0][1].params.project).toBe('8')
    expect(wrapper.get('h1').text()).toBe('أصول المشروع')
    wrapper.unmount()
  })
  it('shows loading, empty, and retryable error states', async () => {
    let resolve
    api.get.mockImplementationOnce(() => new Promise(done => { resolve = done }))
    const { wrapper } = await render()
    expect(wrapper.get('[role="status"]').text()).toContain('تحميل')
    resolve(listing()); await flushPromises()
    expect(wrapper.text()).toContain('لا توجد أصول مطابقة')
    api.get.mockRejectedValueOnce(new Error('offline'))
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تحميل')
    api.get.mockResolvedValue(listing([asset]))
    await wrapper.get('[role="alert"] button').trigger('click'); await flushPromises()
    expect(wrapper.find('a[href="/assets/4"]').exists()).toBe(true)
    wrapper.unmount()
  })
  it('escapes hostile filenames and highlights Arabic without rendering HTML', () => {
    const wrapper = mount(SearchHighlight, { props: { text: '<img src=x onerror=alert(1)> رحلة', query: 'رحلة' } })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.get('mark').text()).toBe('رحلة')
    expect(wrapper.text()).toContain('<img src=x')
  })
  it('queries facet options with pagination and emits the selected ID', async () => {
    api.get.mockResolvedValue(listing([{ id: 10, name: 'زيارات' }], { next: '/api/library/options/?page=2' }))
    const wrapper = mount(LibraryLookup, { props: { kind: 'category', label: 'التصنيف' } })
    expect(api.get).not.toHaveBeenCalled()
    await wrapper.find('button').trigger('click'); await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'التالي').trigger('click'); await flushPromises()
    expect(api.get.mock.calls.at(-1)[1].params.page).toBe(2)
    await wrapper.findAll('button').find(button => button.text() === 'زيارات').trigger('click')
    expect(wrapper.emitted('update:modelValue')[0]).toEqual(['10'])
    wrapper.unmount()
  })
  it('protects all three library routes through the authentication guard', async () => {
    useAuthStore().user = null
    for (const name of ['library', 'asset-detail', 'project-assets']) {
      const route = routes.find(item => item.name === name)
      expect(route.meta.requiresAuth).toBe(true)
      expect(await authGuard({ meta: route.meta, fullPath: route.path })).toMatchObject({ name: 'login' })
    }
  })
})

describe('asset details', () => {
  it('renders protected previews, visible contexts, taxonomy links and related assets', async () => {
    api.get.mockImplementation(url => Promise.resolve(url.endsWith('/related/') ? listing([{ ...asset, id: 5 }]) : { data: asset }))
    const { wrapper } = await render('/assets/4')
    expect(wrapper.get('h1').text()).toBe('رحلة.jpg')
    expect(wrapper.get('img').attributes('src')).toBe('/api/assets/4/preview/')
    expect(wrapper.find('a[href="/projects/8/assets"]').text()).toBe('مشروع الزيارة')
    expect(wrapper.find('a[href="/library?category_id=2"]').text()).toBe('زيارات')
    expect(wrapper.find('a[href="/assets/5"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('لا يعني تشابه')
    await wrapper.get('img').trigger('error')
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تحميل المعاينة')
    wrapper.unmount()
  })
  it('shows the same unavailable state for hidden and missing assets', async () => {
    api.get.mockRejectedValue({ response: { status: 404 } })
    const { wrapper } = await render('/assets/999')
    expect(wrapper.get('[role="alert"]').text()).toContain('غير موجود أو غير متاح')
    expect(wrapper.find('a.primary').exists()).toBe(false)
    expect(api.get).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('renders native video previews without assuming every video is browser compatible', async () => {
    api.get.mockImplementation(url => Promise.resolve(url.endsWith('/related/') ? listing() : { data: { ...asset, media_type: 'video' } }))
    const { wrapper } = await render('/assets/4')
    expect(wrapper.get('video').attributes('preload')).toBe('metadata')
    expect(wrapper.text()).toContain('لا توجد أصول مرتبطة')
    wrapper.unmount()
  })
})
