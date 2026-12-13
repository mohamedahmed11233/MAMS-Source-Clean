import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes } from '../router'
import AppLayout from '../components/AppLayout.vue'
import MediaLibraryView from '../views/MediaLibraryView.vue'
import LibraryView from '../views/LibraryView.vue'
import LibraryAssetCard from '../components/LibraryAssetCard.vue'
import LibraryLookup from '../components/LibraryLookup.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn() }, setCsrfToken: vi.fn(), roleLabels: { administrator: 'مدير النظام', editor: 'محرر', viewer: 'مشاهد' } }))
const asset = { id: 42, original_filename: 'ملف <script>.mp4', media_type: 'video', size_bytes: 4030167, thumbnail_url: '/api/assets/42/thumbnail/', preview_url: '/api/assets/42/preview/', is_sensitive: false, notes: 'لا تظهر هذه الملاحظة على البطاقة', uploader: { username: 'hidden-uploader' }, projects: [{ name: 'لا تظهر شرائح مشاريع' }] }
const listing = (results = [asset], extra = {}) => ({ data: { count: results.length, next: null, previous: null, results, ...extra } })
let pinia, wrappers
beforeEach(() => {
  vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); wrappers = []
  useAuthStore().user = { id: 1, username: 'admin', role: 'administrator' }; useAuthStore().hydrated = true
  api.get.mockImplementation(url => Promise.resolve(url === 'assets/' ? listing() : listing([])))
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
async function render(path = '/library', shell = false) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path); await router.isReady()
  const wrapper = mount(shell ? { components: { AppLayout }, template: '<AppLayout pilot><RouterView /></AppLayout>' } : MediaLibraryView, { global: { plugins: [pinia, router] } })
  wrappers.push(wrapper); await flushPromises()
  return { wrapper, router }
}
function button(wrapper, label) { return wrapper.findAll('button').find(item => item.text().trim() === label || item.attributes('aria-label') === label) }

describe('Media Library pilot', () => {
  it('uses the new view only for the general library and its search alias', async () => {
    expect(routes.find(route => route.name === 'library').component).toBe(MediaLibraryView)
    expect(routes.find(route => route.name === 'project-assets').component).toBe(LibraryView)
    const { wrapper, router } = await render('/search?media_type=image')
    expect(router.currentRoute.value.name).toBe('library')
    expect(wrapper.get('h1').text()).toBe('نتائج البحث')
    expect(api.get).toHaveBeenCalledWith('assets/', { params: { page_size: 8, media_type: 'image' } })
  })
  it('renders a single existing header search, restores URL text and keeps filters on submit', async () => {
    const { wrapper, router } = await render('/library?q=قديم&media_type=video&page=3', true)
    expect(wrapper.findAll('input[aria-label="بحث في الوسائط"]').length).toBe(1)
    expect(wrapper.get('input[aria-label="بحث في الوسائط"]').element.value).toBe('قديم')
    await wrapper.get('input[aria-label="بحث في الوسائط"]').setValue('جديد')
    await wrapper.get('form[role="search"]').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ q: 'جديد', media_type: 'video' })
    expect(router.currentRoute.value.query.page).toBeUndefined()
    expect(api.get.mock.calls.filter(([url]) => url === 'assets/').at(-1)[1].params.q).toBe('جديد')
    router.back(); await flushPromises()
    expect(wrapper.get('input[aria-label="بحث في الوسائط"]').element.value).toBe('قديم')
  })
  it('can clear header search without dropping the selected filters', async () => {
    const { wrapper, router } = await render('/library?q=نص&category_id=2', true)
    await wrapper.get('input[aria-label="بحث في الوسائط"]').setValue('')
    await wrapper.get('form[role="search"]').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ category_id: '2' })
  })
  it('shows only the approved card fields and actual protected URLs', async () => {
    const { wrapper } = await render()
    const card = wrapper.get('.library-asset')
    expect(card.get('a').attributes('href')).toBe('/assets/42')
    expect(card.get('img').attributes('src')).toBe(asset.thumbnail_url)
    expect(card.text()).toContain(asset.original_filename)
    expect(card.get('h2').attributes('title')).toBe(asset.original_filename)
    expect(card.find('script').exists()).toBe(false)
    expect(card.text()).toContain('ميجابايت')
    expect(card.text()).not.toContain('hidden-uploader')
    expect(card.text()).not.toContain(asset.notes)
    expect(card.text()).not.toContain('شرائح مشاريع')
    expect(wrapper.find('.library-video-indicator').exists()).toBe(true)
    expect(wrapper.find('[aria-label="حذف"]').exists()).toBe(false)
  })
  it('switches grid/list locally without requesting new records', async () => {
    const { wrapper } = await render()
    const before = api.get.mock.calls.length
    await button(wrapper, 'قائمة').trigger('click')
    expect(wrapper.get('.library-results').classes()).toContain('is-list')
    expect(wrapper.get('button[aria-label="قائمة"]').attributes('aria-pressed')).toBe('true')
    expect(api.get.mock.calls.length).toBe(before)
    await button(wrapper, 'شبكة').trigger('click')
    expect(wrapper.get('.library-results').classes()).not.toContain('is-list')
  })
  it('applies media type and resets the current page', async () => {
    const { wrapper, router } = await render('/library?page=3&q=تصوير')
    await wrapper.get('.library-type select').setValue('audio'); await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ q: 'تصوير', media_type: 'audio', page_size: '8' })
    expect(router.currentRoute.value.query.page).toBeUndefined()
  })
  it('keeps advanced controls collapsed and applies the supported fields', async () => {
    const { wrapper, router } = await render()
    expect(wrapper.find('#library-advanced').exists()).toBe(false)
    await wrapper.get('.library-advanced-toggle').trigger('click')
    await wrapper.get('#library-advanced input[maxlength="255"]').setValue('رحلة')
    await wrapper.get('#library-advanced select').setValue('ongoing')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ filename: 'رحلة', project_type: 'ongoing' })
    expect(api.get.mock.calls.at(-1)[1].params).toMatchObject({ filename: 'رحلة', project_type: 'ongoing' })
  })
  it('preserves text-filter deep links and lets users clear them', async () => {
    const { wrapper, router } = await render('/library?tag=قديم&category=فئة&uploader=اسم')
    expect(api.get.mock.calls[0][1].params).toMatchObject({ tag: 'قديم', category: 'فئة', uploader: 'اسم' })
    await button(wrapper, 'مسح نص الوسم').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.tag).toBeUndefined()
    expect(router.currentRoute.value.query.category).toBe('فئة')
  })
  it('selects one real project option from the existing API', async () => {
    api.get.mockImplementation(url => Promise.resolve(url === 'library/options/' ? listing([{ id: 8, name: 'مشروع فعلي' }]) : listing()))
    const { wrapper, router } = await render()
    await wrapper.get('button[aria-label="المشروع: الكل"]').trigger('click'); await flushPromises()
    expect(api.get).toHaveBeenCalledWith('library/options/', { params: { kind: 'project', q: '', page: 1, page_size: 10 } })
    await button(wrapper, 'مشروع فعلي').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.project).toBe('8')
    expect(wrapper.get('button[aria-label="المشروع: مشروع فعلي"]').exists()).toBe(true)
    await button(wrapper, 'مسح المشروع').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.project).toBeUndefined()
  })
  it('validates inverted dates and sends the selected date field and inclusive bounds', async () => {
    const { wrapper, router } = await render()
    const inputs = wrapper.findAll('input[type="date"]')
    await inputs[0].setValue('2026-11-30'); await inputs[1].setValue('2026-11-28')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('تاريخ النهاية')
    expect(api.get).toHaveBeenCalledOnce()
    await inputs[1].setValue('2026-11-30')
    await wrapper.get('.library-date-panel select').setValue('capture_date')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ date_field: 'capture_date', date_from: '2026-11-30', date_to: '2026-11-30' })
  })
  it('offers only supported sorting and relevance when there is a query', async () => {
    const { wrapper, router } = await render()
    expect(wrapper.find('.library-toolbar option[value="relevance"]').exists()).toBe(false)
    await router.push('/library?q=رحلة'); await flushPromises()
    expect(wrapper.find('.library-toolbar option[value="relevance"]').exists()).toBe(true)
    await wrapper.get('.library-toolbar select').setValue('relevance'); await flushPromises()
    expect(api.get.mock.calls.at(-1)[1].params.ordering).toBe('relevance')
    expect(wrapper.find('.library-toolbar option[value="size"]').exists()).toBe(false)
  })
  it('falls back to newest when a relevance bookmark has no search, and clears relevance with header text', async () => {
    const { wrapper, router } = await render('/library?ordering=relevance', true)
    expect(wrapper.get('.library-toolbar select').element.value).toBe('newest')
    await router.push('/library?q=رحلة&ordering=relevance&media_type=video'); await flushPromises()
    await wrapper.get('input[aria-label="بحث في الوسائط"]').setValue('')
    await wrapper.get('form[role="search"]').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ media_type: 'video' })
    expect(wrapper.get('.library-toolbar select').element.value).toBe('newest')
  })
  it('preserves paging parameters and uses server next/previous availability', async () => {
    api.get.mockResolvedValue(listing([asset], { count: 17, next: '/api/assets/?page=2', previous: null }))
    const { wrapper, router } = await render('/library?project=8')
    expect(button(wrapper, 'الصفحة السابقة').attributes('disabled')).toBeDefined()
    await button(wrapper, 'الصفحة التالية').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ project: '8', page: '2' })
    await wrapper.get('.library-page-size select').setValue('16'); await flushPromises()
    expect(router.currentRoute.value.query.page).toBeUndefined()
    expect(router.currentRoute.value.query.page_size).toBe('16')
    expect(wrapper.get('.library-pagination p').text()).toContain('١–١٦')
  })
  it('keeps old page-size deep links functional', async () => {
    const { wrapper } = await render('/library?page_size=24')
    expect(wrapper.get('.library-page-size select').element.value).toBe('24')
    expect(api.get.mock.calls[0][1].params.page_size).toBe('24')
  })
  it('distinguishes empty library from no matching results and resets the latter', async () => {
    api.get.mockResolvedValue(listing([]))
    const { wrapper, router } = await render()
    expect(wrapper.text()).toContain('لا توجد مواد في المكتبة بعد')
    expect(wrapper.find('.library-empty a[href="/upload"]').exists()).toBe(true)
    await router.push('/library?q=غيرموجود'); await flushPromises()
    expect(wrapper.text()).toContain('لا توجد نتائج مطابقة')
    await wrapper.get('.library-empty button').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })
  it('hides upload actions for viewers while leaving browsing available', async () => {
    useAuthStore().user = { id: 3, role: 'viewer' }
    api.get.mockResolvedValue(listing([]))
    const { wrapper } = await render()
    expect(wrapper.find('a[href="/upload"]').exists()).toBe(false)
    expect(wrapper.get('h1').text()).toBe('مكتبة الوسائط')
  })
  it('renders loading skeletons without pretending to know the result count', async () => {
    let finish
    api.get.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await render()
    expect(wrapper.findAll('.library-skeleton')).toHaveLength(8)
    expect(wrapper.get('.library-count').text()).toBe('جارٍ التحميل…')
    expect(button(wrapper, 'الصفحة التالية').attributes('disabled')).toBeDefined()
    finish(listing()); await flushPromises()
    expect(wrapper.find('.library-loading').exists()).toBe(false)
  })
  it('keeps errors distinct from empty results and supports manual retry', async () => {
    api.get.mockRejectedValueOnce(new Error('offline'))
    const { wrapper } = await render()
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تحميل المواد')
    expect(wrapper.text()).not.toContain('لا توجد مواد في المكتبة بعد')
    expect(wrapper.get('.library-count').text()).toBe('العدد غير متاح')
    await wrapper.get('[role="alert"] button').trigger('click'); await flushPromises()
    expect(wrapper.find('.library-asset').exists()).toBe(true)
  })
  it('uses RTL and has no extra search input inside the screen', async () => {
    const { wrapper } = await render()
    expect(wrapper.get('section').attributes()).toMatchObject({ dir: 'rtl', lang: 'ar' })
    expect(wrapper.find('input[type="search"]').exists()).toBe(false)
    expect(wrapper.find('input[aria-label="بحث في الوسائط"]').exists()).toBe(false)
  })
})

describe('media availability and lookups', () => {
  it('falls back after a thumbnail error and does not imply a playable preview', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes }); await router.push('/library')
    const wrapper = mount(LibraryAssetCard, { props: { asset: { ...asset, is_sensitive: true } }, global: { plugins: [router] } }); wrappers.push(wrapper)
    expect(wrapper.text()).toContain('مقيّد')
    await wrapper.get('img').trigger('error')
    expect(wrapper.text()).toContain('المعاينة غير متاحة')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('.library-video-indicator').exists()).toBe(false)
    await wrapper.setProps({ asset: { ...asset, thumbnail_url: '/new-thumbnail' } })
    expect(wrapper.get('img').attributes('src')).toBe('/new-thumbnail')
  })
  it('uses real type fallbacks and never invents previews or missing sizes', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes }); await router.push('/library')
    for (const type of ['audio', 'project_file']) {
      const wrapper = mount(LibraryAssetCard, { props: { asset: { ...asset, media_type: type, thumbnail_url: null, preview_url: null, size_bytes: null } }, global: { plugins: [router] } }); wrappers.push(wrapper)
      expect(wrapper.find('img').exists()).toBe(false)
      expect(wrapper.find('video').exists()).toBe(false)
      expect(wrapper.text()).toContain('الحجم غير متاح')
    }
  })
  it('retries a failed compact option request and preserves the legacy component mode', async () => {
    api.get.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(listing([{ id: 2, name: 'زيارات' }]))
    const wrapper = mount(LibraryLookup, { props: { compact: true, kind: 'category', label: 'التصنيف', placeholder: 'كل التصنيفات' } }); wrappers.push(wrapper)
    await wrapper.get('button').trigger('click'); await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تحميل الخيارات')
    await button(wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises()
    await button(wrapper, 'زيارات').trigger('click')
    expect(wrapper.emitted('update:modelValue')[0]).toEqual(['2'])
    await wrapper.setProps({ compact: false })
    expect(wrapper.find('span.mb-1').text()).toBe('التصنيف')
  })
})
