import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes } from '../router'
import AppLayout from '../components/AppLayout.vue'
import MediaLibraryView from '../views/MediaLibraryView.vue'
import LibraryLookup from '../components/LibraryLookup.vue'
vi.mock('../services/api', () => ({ api: { get: vi.fn() }, setCsrfToken: vi.fn(), roleLabels: { viewer: 'مشاهد', administrator: 'مدير النظام' } }))
const record = { id: 9, original_filename: 'اليوم <script>.mp4', media_type: 'video', size_bytes: 2048, notes: 'وصف اليوم الفعلي', uploader: { id: 1, username: 'actual-editor' }, uploaded_at: '2026-12-02T10:00:00Z', thumbnail_url: '/api/assets/9/thumbnail/', preview_url: '/api/assets/9/preview/', width: 1920, height: 1080, duration_seconds: '62.500', processing_status: 'ready' }
const page = (results = [record], extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
let pinia, wrappers
beforeEach(() => {
  vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); wrappers = []
  useAuthStore().user = { id: 1, role: 'viewer', username: 'viewer' }; useAuthStore().hydrated = true
  api.get.mockImplementation(url => Promise.resolve(url === 'assets/' ? page() : page([])))
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
async function render(path = '/search?q=اليوم', shell = false) {
  const router = createRouter({ history: createMemoryHistory(), routes }); await router.push(path); await router.isReady()
  const wrapper = mount(shell ? { components: { AppLayout }, template: '<AppLayout pilot><RouterView /></AppLayout>' } : MediaLibraryView, { attachTo: document.body, global: { plugins: [pinia, router] } })
  wrappers.push(wrapper); await flushPromises(); return { wrapper, router }
}

describe('Search Results pilot', () => {
  it('has one prominent search input in the page and no competing header search', async () => {
    const { wrapper } = await render('/search?q=اليوم', true)
    expect(wrapper.findAll('input[aria-label="بحث في الوسائط"]')).toHaveLength(1)
    expect(wrapper.find('.mams-header form[role=search]').exists()).toBe(false)
    expect(wrapper.get('.search-main input').element.value).toBe('اليوم')
    expect(wrapper.get('h1').text()).toContain('نتائج البحث عن: «اليوم»')
    expect(wrapper.get('.search-main input').attributes('maxlength')).toBe('200')
    expect(wrapper.find('form form').exists()).toBe(false)
  })
  it('submits a new query while preserving applied filters and dropping page', async () => {
    const { wrapper, router } = await render('/search?q=قديم&media_type=video&project=2&page=3')
    await wrapper.get('.search-main input').setValue('جديد'); await wrapper.get('form[role=search]').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ q: 'جديد', media_type: 'video', project: '2' })
    expect(api.get).toHaveBeenLastCalledWith('assets/', { params: { page_size: 8, q: 'جديد', media_type: 'video', project: '2' } })
  })
  it('clears only the query and removes relevance when no query remains', async () => {
    const { wrapper, router } = await render('/search?q=اليوم&ordering=relevance&category_id=3')
    await wrapper.get('button[aria-label="مسح نص البحث"]').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ category_id: '3' })
    expect(wrapper.get('h1').text()).toBe('نتائج البحث')
    expect(wrapper.get('.search-main input').element.value).toBe('')
  })
  it('applies visible advanced drafts together with the primary search instead of silently discarding them', async () => {
    const { wrapper, router } = await render()
    await wrapper.get('.library-advanced-toggle').trigger('click')
    await wrapper.get('#library-advanced input[maxlength="255"]').setValue('final')
    await wrapper.get('.search-main input').setValue('فيديو')
    await wrapper.get('form[role=search]').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ q: 'فيديو', filename: 'final' })
    expect(api.get.mock.calls.at(-1)[1].params).toMatchObject({ q: 'فيديو', filename: 'final' })
  })
  it('validates draft date bounds before the primary search submits', async () => {
    const { wrapper } = await render(), dates = wrapper.findAll('input[type=date]')
    await dates[0].setValue('2026-12-03'); await dates[1].setValue('2026-12-01')
    const calls = api.get.mock.calls.length
    await wrapper.get('form[role=search]').trigger('submit'); await flushPromises()
    expect(api.get.mock.calls).toHaveLength(calls)
    expect(wrapper.get('[role=alert]').text()).toContain('تاريخ النهاية')
  })
  it('uses safe ID chips for deep links and clears date bounds together', async () => {
    const { wrapper, router } = await render('/search?q=اليوم&project=222&date_from=2026-12-01&date_to=2026-12-02&date_field=capture_date')
    expect(wrapper.get('.search-applied').text()).toContain('المشروع: رقم 222')
    expect(wrapper.get('.search-applied').text()).toContain('تاريخ الالتقاط')
    await wrapper.get('button[aria-label="مسح تاريخ الالتقاط"]').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ q: 'اليوم', project: '222' })
  })
  it('shows an actual picked name without inventing project names or counts', async () => {
    const { wrapper, router } = await render()
    const lookup = wrapper.findAllComponents(LibraryLookup).find(item => item.props('kind') === 'project')
    lookup.vm.$emit('selected', { id: 2, name: 'مشروع فعلي' }); lookup.vm.$emit('update:modelValue', '2'); await flushPromises()
    expect(router.currentRoute.value.query.project).toBe('2')
    expect(wrapper.get('.search-applied').text()).toContain('المشروع: مشروع فعلي')
    expect(wrapper.findAll('.library-type option').some(item => /\d/.test(item.text()))).toBe(false)
  })
  it('resets filters while keeping query, page size and sort', async () => {
    const { wrapper, router } = await render('/search?q=اليوم&media_type=image&project_type=ongoing&ordering=filename&page_size=16&page=3')
    await wrapper.findAll('button').find(item => item.text() === 'إعادة تعيين الفلاتر').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ q: 'اليوم', ordering: 'filename', page_size: '16' })
  })
  it('displays only actual result metadata and keeps previews in Asset Details', async () => {
    const { wrapper } = await render()
    const card = wrapper.get('.library-asset')
    expect(card.text()).toContain(record.original_filename); expect(card.text()).toContain(record.notes); expect(card.text()).toContain('actual-editor')
    expect(card.get('img').attributes('src')).toBe(record.thumbnail_url)
    expect(card.text()).toContain('1920 × 1080'); expect(card.text()).toContain('01:02')
    expect(card.find('script').exists()).toBe(false); expect(card.find('video').exists()).toBe(false)
    expect(card.get('a').attributes('href')).toBe('/assets/9')
    expect(card.findAll('mark').length).toBeGreaterThan(1)
    expect(card.text()).not.toContain('معتمد'); expect(card.text()).not.toContain('جديد')
  })
  it.each(['audio', 'project_file'])('uses a generic %s fallback without invented media metadata', async type => {
    api.get.mockResolvedValue(page([{ id: 1, original_filename: 'actual-file', media_type: type, thumbnail_url: null, preview_url: null, size_bytes: null }]))
    const { wrapper } = await render(), card = wrapper.get('.library-asset')
    expect(card.find('.search-media-icon').exists()).toBe(true)
    expect(card.find('img').exists()).toBe(false); expect(card.find('video').exists()).toBe(false); expect(card.find('audio').exists()).toBe(false)
    expect(card.find('.search-media-facts').exists()).toBe(false); expect(card.find('.search-asset-context').text()).toBe('')
  })
  it.each(['pending', 'failed', 'queue_failed'])('uses real %s processing state without percentages', async state => {
    api.get.mockResolvedValue(page([{ ...record, thumbnail_url: null, preview_url: null, processing_status: state }]))
    const { wrapper } = await render()
    expect(wrapper.get('.library-thumbnail-fallback').text()).toBe({ pending: 'في انتظار المعالجة', failed: 'فشلت المعالجة', queue_failed: 'تعذر بدء المعالجة' }[state])
    expect(wrapper.get('.library-asset').text()).not.toContain('%')
  })
  it('uses one count response for heading/range/page buttons and sends page selection', async () => {
    api.get.mockImplementation(url => Promise.resolve(url === 'assets/' ? page([record], { count: 42, next: 'page2' }) : page([])))
    const { wrapper, router } = await render()
    expect(wrapper.get('.library-count').text()).toContain((42).toLocaleString('ar-EG'))
    expect(wrapper.get('.search-results-summary').text()).toContain((42).toLocaleString('ar-EG'))
    expect(wrapper.findAll('.library-pagination button[aria-label^="الصفحة "]').some(item => item.attributes('aria-label') === 'الصفحة 5')).toBe(true)
    await wrapper.get('button[aria-label="الصفحة 2"]').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.page).toBe('2')
  })
  it('keeps the normal Media Library compact and its existing header search intact', async () => {
    const { wrapper } = await render('/library', true)
    expect(wrapper.get('h1').text()).toBe('مكتبة الوسائط')
    expect(wrapper.find('.search-panel').exists()).toBe(false)
    expect(wrapper.find('.mams-header form[role=search]').exists()).toBe(true)
    expect(wrapper.find('.search-asset-notes').exists()).toBe(false)
  })
  it('shows no-result/reset and retryable error states without fake cards or totals', async () => {
    api.get.mockResolvedValue(page([])); const { wrapper } = await render()
    expect(wrapper.text()).toContain('لا توجد نتائج مطابقة'); expect(wrapper.find('.library-asset').exists()).toBe(false)
    api.get.mockRejectedValueOnce(new Error('offline')); await wrapper.get('form[role=search]').trigger('submit'); await flushPromises()
    expect(wrapper.get('[role=alert]').text()).toContain('تعذر تحميل المواد')
    expect(wrapper.get('.library-count').text()).toBe('العدد غير متاح')
    api.get.mockResolvedValue(page()); await wrapper.get('[role=alert] button').trigger('click'); await flushPromises()
    expect(wrapper.find('.library-asset').exists()).toBe(true)
  })
})
