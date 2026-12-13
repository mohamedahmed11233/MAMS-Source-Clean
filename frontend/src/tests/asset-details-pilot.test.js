import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes } from '../router'
import AssetDetailView from '../views/AssetDetailView.vue'
import AssetMetadataEditor from '../components/AssetMetadataEditor.vue'
import UploadTaxonomy from '../components/UploadTaxonomy.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), delete: vi.fn() }, setCsrfToken: vi.fn(), roleLabels: {} }))
const original = { id: 4, original_filename: 'ملف <script>.mp4', media_type: 'video', notes: 'وصف فعلي', capture_date: '2026-11-28T10:12:43.123Z', uploaded_at: '2026-11-28T10:15:00Z', created_at: '2026-11-28T10:15:00Z', updated_at: '2026-11-28T10:16:00Z', uploaded_by: 1, uploader: { id: 1, username: 'editor' }, size_bytes: 4030167, width: 1920, height: 1080, duration_seconds: '66.45', processing_status: 'ready', integrity_status: 'valid', media_metadata: { video_codec: 'h264', audio_codec: 'aac' }, tag_labels: [{ id: 2, name: 'زيارة' }], category_labels: [{ id: 3, name: 'أنشطة' }], projects: [{ id: 8, name: 'مشروع فعلي', project_type: 'recurring_occasion' }], occurrences: [{ id: 9, title: 'مجلدًا فعليًا', project_id: 8 }], versions: [{ id: 10, number: 2, project_id: 8, occurrence_id: 9 }], thumbnail_url: '/api/assets/4/thumbnail/', preview_url: '/api/assets/4/preview/', download_url: '/api/assets/4/download/', is_sensitive: false }
const page = (results = [], extra = {}) => ({ data: { count: results.length, next: null, previous: null, results, ...extra } })
let pinia, wrappers, record
beforeEach(() => {
  vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); wrappers = []; record = structuredClone(original)
  useAuthStore().user = { id: 1, username: 'admin', role: 'administrator' }; useAuthStore().hydrated = true
  api.get.mockImplementation(url => Promise.resolve(url.includes('/related/') || ['tags/', 'categories/'].includes(url) ? page() : { data: structuredClone(record) }))
  api.patch.mockResolvedValue({ data: {} }); api.post.mockResolvedValue({ data: {} })
})
afterEach(() => { wrappers.forEach(wrapper => wrapper.unmount()); vi.useRealTimers() })
async function render(path = '/assets/4') {
  const router = createRouter({ history: createMemoryHistory(), routes }); await router.push(path); await router.isReady()
  const wrapper = mount(AssetDetailView, { attachTo: document.body, global: { plugins: [pinia, router] } }); wrappers.push(wrapper); await flushPromises()
  return { wrapper, router }
}
async function edit(asset = original, role = 'administrator') {
  useAuthStore().user = { id: 1, role }
  const wrapper = mount(AssetMetadataEditor, { props: { asset }, attachTo: document.body, global: { plugins: [pinia] } }); wrappers.push(wrapper); await flushPromises(); return wrapper
}
const button = (wrapper, text) => wrapper.findAll('button').find(item => item.text().trim() === text)

describe('Asset Details pilot presentation', () => {
  it('shows all original source paths to an Administrator', async () => {
    record.source_paths = [
      { root_alias: 'archive', relative_path: 'WF-TEST صور/الأصل.jpg' },
      { root_alias: 'archive', relative_path: 'WF-TEST آخر/نسخة.jpg' },
    ]
    const { wrapper } = await render()
    expect(wrapper.text()).toContain('مصدر الملف')
    for (const source of record.source_paths) {
      expect(wrapper.text()).toContain(source.relative_path)
    }
  })
  it.each(['editor', 'viewer'])('hides the source field for a %s', async role => {
    useAuthStore().user = { id: 2, role }
    record.source_paths = [{ root_alias: 'archive', relative_path: 'WF-TEST صور/الأصل.jpg' }]
    const { wrapper } = await render()
    expect(wrapper.text()).not.toContain('مصدر الملف')
    expect(wrapper.text()).not.toContain(record.source_paths[0].relative_path)
  })
  it('omits the source field for an asset without provenance', async () => {
    record.source_paths = []
    const { wrapper } = await render()
    expect(wrapper.text()).not.toContain('مصدر الملف')
  })
  it('renders the supplied composition with actual fields and one native video player', async () => {
    const { wrapper } = await render()
    expect(wrapper.get('section').attributes('dir')).toBe('rtl')
    expect(wrapper.get('h1').text()).toBe(original.original_filename)
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.findAll('video')).toHaveLength(1)
    expect(wrapper.get('video').attributes()).toMatchObject({ src: original.preview_url, poster: original.thumbnail_url, preload: 'metadata', controls: '' })
    expect(wrapper.text()).toContain('1920 × 1080')
    expect(wrapper.text()).toContain('01:06')
    expect(wrapper.text()).toContain('وصف فعلي')
    expect(wrapper.find('a[href="/api/assets/4/download/"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('50 fps')
    expect(wrapper.text()).not.toContain('النسخة الحالية')
    expect(wrapper.text()).not.toContain('تاريخ الارتباط')
  })
  it('shows actual linked contexts without inventing asset approval/revision states', async () => {
    const { wrapper } = await render()
    expect(wrapper.find('a[href="/projects/8/assets"]').text()).toBe('مشروع فعلي')
    expect(wrapper.findAll('a[href="/projects/8/workflow?occurrence=9"]').length).toBe(2)
    expect(wrapper.text()).toContain('إصدارات المشاريع المرتبطة')
    expect(wrapper.text()).not.toContain('معتمد')
    expect(wrapper.text()).not.toContain('أرشيف')
  })
  it('switches accessible tabs and exposes only extracted technical values', async () => {
    const { wrapper } = await render()
    expect(wrapper.get('#asset-panel-technical').isVisible()).toBe(false)
    await wrapper.get('#asset-tab-technical').trigger('click')
    expect(wrapper.get('#asset-panel-technical').isVisible()).toBe(true)
    expect(wrapper.get('#asset-tab-technical').attributes('aria-selected')).toBe('true')
    expect(wrapper.get('#asset-panel-technical').text()).toContain('h264')
    expect(wrapper.get('#asset-panel-technical').text()).toContain('aac')
    expect(wrapper.get('#asset-panel-links').isVisible()).toBe(false)
  })
  it('supports RTL keyboard tab navigation with restored focus', async () => {
    const { wrapper } = await render()
    wrapper.get('#asset-tab-links').element.focus()
    await wrapper.get('#asset-tab-links').trigger('keydown', { key: 'ArrowLeft' })
    expect(wrapper.get('#asset-tab-related').attributes('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(wrapper.get('#asset-tab-related').element)
    await wrapper.get('#asset-tab-related').trigger('keydown', { key: 'Home' })
    expect(wrapper.get('#asset-tab-links').attributes('aria-selected')).toBe('true')
  })
  it('uses an image preview and offers reload after a real image error', async () => {
    record.media_type = 'image'; const { wrapper } = await render()
    await wrapper.get('.asset-preview img').trigger('error')
    expect(wrapper.get('.asset-preview [role="alert"]').text()).toContain('تعذر تحميل المعاينة')
    await wrapper.get('.asset-preview button').trigger('click'); await flushPromises()
    expect(wrapper.get('.asset-preview img').attributes('src')).toBe(original.preview_url)
  })
  it.each(['audio', 'project_file'])('does not invent a %s player', async type => {
    record.media_type = type; record.preview_url = null
    const { wrapper } = await render()
    expect(wrapper.find('audio').exists()).toBe(false)
    expect(wrapper.find('video').exists()).toBe(false)
    expect(wrapper.get('.asset-preview').text()).toContain('لا تتوفر معاينة')
  })
  it('distinguishes missing metadata and zero duration without fake defaults', async () => {
    Object.assign(record, { size_bytes: null, width: null, height: null, capture_date: null, duration_seconds: '0.000', uploader: null })
    const { wrapper } = await render()
    expect(wrapper.get('.asset-facts').text()).toContain('غير متاح')
    expect(wrapper.get('.asset-facts').text()).toContain('غير مسجل')
    expect(wrapper.get('.asset-facts').text()).toContain('00:00')
    expect(wrapper.get('.asset-facts').text()).not.toContain('0 ميجابايت')
  })
  it('respects viewer actions and absent download permission independently of metadata access', async () => {
    useAuthStore().user = { id: 2, role: 'viewer' }; record.download_url = null; record.is_sensitive = true
    const { wrapper } = await render()
    expect(wrapper.text()).toContain('حساس')
    expect(button(wrapper, 'تعديل')).toBeUndefined()
    expect(button(wrapper, 'نقل إلى سلة المحذوفات')).toBeUndefined()
    expect(button(wrapper, 'إعادة المعالجة')).toBeUndefined()
    expect(button(wrapper, 'فحص السلامة')).toBeUndefined()
    expect(wrapper.find('a[href$="/download/"]').exists()).toBe(false)
  })
  it('preserves the uploaded record when object-level recycling is rejected', async () => {
    api.delete.mockRejectedValue({ response: { status: 404 } })
    const { wrapper, router } = await render()
    await button(wrapper, 'نقل إلى سلة المحذوفات').trigger('click')
    expect(api.delete).not.toHaveBeenCalled()
    await button(wrapper, 'تأكيد النقل للسلة').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.path).toBe('/assets/4')
    expect(wrapper.text()).toContain('تعذر نقل الأصل')
  })
  it('paginates actual related results and handles their errors independently', async () => {
    api.get.mockImplementation(url => Promise.resolve(url.includes('/related/') ? page([{ ...original, id: 7 }], { count: 7, next: '/api/assets/4/related/?page=2' }) : { data: record }))
    const { wrapper } = await render()
    expect(wrapper.get('#asset-tab-related').text()).toContain('٧')
    await wrapper.get('#asset-tab-related').trigger('click')
    expect(wrapper.find('a[href="/assets/7"]').exists()).toBe(true)
    api.get.mockRejectedValueOnce(new Error('offline'))
    await button(wrapper, 'التالي').trigger('click'); await flushPromises()
    expect(wrapper.get('#asset-panel-related [role="alert"]').text()).toContain('تعذر تحميل الأصول المرتبطة')
    expect(wrapper.get('h1').text()).toBe(record.original_filename)
  })
})

describe('Asset Details processing and refresh', () => {
  it('polls state only and stops once processing becomes ready', async () => {
    vi.useFakeTimers(); record.processing_status = 'pending'; record.preview_url = null
    const { wrapper } = await render()
    expect(wrapper.get('.asset-preview').text()).toContain('بانتظار المعالجة')
    record.processing_status = 'ready'; record.preview_url = original.preview_url
    await vi.advanceTimersByTimeAsync(3000); await flushPromises()
    expect(wrapper.find('video').exists()).toBe(true)
    const requests = api.get.mock.calls.length
    await vi.advanceTimersByTimeAsync(9000); expect(api.get.mock.calls.length).toBe(requests)
    expect(wrapper.text()).not.toContain('%')
  })
  it('stops polling after leaving Details', async () => {
    vi.useFakeTimers(); record.processing_status = 'pending'; record.preview_url = null
    const { wrapper } = await render()
    const requests = api.get.mock.calls.length
    wrapper.unmount(); wrappers = []
    await vi.advanceTimersByTimeAsync(9000)
    expect(api.get.mock.calls.length).toBe(requests)
  })
  it('retries failed processing explicitly, retaining relationship data', async () => {
    record.processing_status = 'queue_failed'; record.preview_url = null
    api.post.mockResolvedValue({ data: { processing_status: 'queue_failed', processing_error: 'queue_unavailable' } })
    const { wrapper } = await render()
    await button(wrapper, 'إعادة المعالجة').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('assets/4/process/')
    expect(wrapper.text()).toContain('تعذّرت جدولة المعالجة')
    expect(wrapper.text()).toContain('مشروع فعلي')
  })
  it('reports conflicts without claiming success', async () => {
    api.post.mockRejectedValue({ response: { status: 409 } })
    const { wrapper } = await render()
    await button(wrapper, 'إعادة المعالجة').trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('العملية متعارضة')
    expect(wrapper.text()).not.toContain('تم إرسال طلب المعالجة')
  })
  it('verifies integrity and refreshes the authoritative preview state', async () => {
    api.post.mockImplementation(async () => { record.integrity_status = 'invalid'; record.preview_url = null; return { data: { matches: false, checked_at: '2026-11-30T09:00:00Z' } } })
    const { wrapper } = await render()
    await button(wrapper, 'فحص السلامة').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('assets/4/verify/')
    expect(wrapper.find('video').exists()).toBe(false)
    expect(wrapper.text()).toContain('لم يجتز الملف فحص السلامة')
    expect(wrapper.find('a[href$="/download/"]').exists()).toBe(true)
  })
  it('does not offer file processing or integrity actions for metadata-only records', async () => {
    record.processing_status = 'no_file'; record.preview_url = null; record.download_url = null
    const { wrapper } = await render()
    expect(wrapper.get('.asset-preview').text()).toContain('لم يُرفق ملف')
    expect(button(wrapper, 'إعادة المعالجة')).toBeUndefined()
    expect(button(wrapper, 'فحص السلامة')).toBeUndefined()
  })
  it('ignores a late refresh after navigating to a different asset', async () => {
    const { wrapper, router } = await render()
    let finish
    api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    await button(wrapper, 'تحديث الحالة').trigger('click')
    record = { ...record, id: 5, original_filename: 'second.mp4' }
    await router.push('/assets/5'); await flushPromises()
    finish({ data: original }); await flushPromises()
    expect(wrapper.get('h1').text()).toBe('second.mp4')
  })
  it('does not let an older refresh replace the latest response for the same asset', async () => {
    const { wrapper } = await render()
    let finish
    api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    await button(wrapper, 'تحديث الحالة').trigger('click')
    record.notes = 'أحدث بيانات'
    await button(wrapper, 'تحديث الحالة').trigger('click'); await flushPromises()
    finish({ data: original }); await flushPromises()
    expect(wrapper.get('.asset-notes').text()).toBe('أحدث بيانات')
  })
  it('retains accepted metadata save if its subsequent refresh fails', async () => {
    const { wrapper } = await render()
    await button(wrapper, 'تعديل').trigger('click')
    api.get.mockRejectedValueOnce(new Error('offline'))
    await wrapper.get('.asset-editor').trigger('submit'); await flushPromises()
    expect(wrapper.text()).toContain('تم حفظ بيانات الملف')
    expect(wrapper.text()).toContain('تعذر تحديث بيانات الملف')
    expect(wrapper.find('.asset-editor').exists()).toBe(false)
  })
  it('refreshes related records after metadata selections are saved', async () => {
    const { wrapper } = await render()
    await button(wrapper, 'تعديل').trigger('click')
    await wrapper.get('.asset-editor').trigger('submit'); await flushPromises()
    expect(api.get.mock.calls.filter(([url]) => url === 'assets/4/related/')).toHaveLength(2)
    expect(wrapper.text()).toContain('مشروع فعلي')
  })
})

describe('metadata editor', () => {
  it('submits supported fields and preserves capture seconds when unchanged', async () => {
    const wrapper = await edit()
    await wrapper.get('textarea').setValue('ملاحظات محدثة')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.patch).toHaveBeenCalledWith('assets/4/', { notes: 'ملاحظات محدثة', tag_ids: [2], category_ids: [3] })
    expect(wrapper.emitted('saved')[0]).toEqual([4])
    expect(wrapper.find('input[name="original_filename"]').exists()).toBe(false)
  })
  it('submits an explicit cleared capture date and allows Admin classification only', async () => {
    const wrapper = await edit()
    await wrapper.get('input[type="datetime-local"]').setValue('')
    await wrapper.get('input[type="checkbox"]').setValue(true)
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.patch.mock.calls[0][1]).toMatchObject({ capture_date: null, is_sensitive: true })
  })
  it('converts an edited device-local datetime to ISO without sending forbidden fields', async () => {
    const wrapper = await edit(original, 'editor')
    expect(wrapper.find('.asset-sensitive-input').exists()).toBe(false)
    await wrapper.get('input[type="datetime-local"]').setValue('2026-11-30T12:34')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.patch.mock.calls[0][1].capture_date).toBe(new Date('2026-11-30T12:34').toISOString())
    expect(api.patch.mock.calls[0][1]).not.toHaveProperty('is_sensitive')
    expect(api.patch.mock.calls[0][1]).not.toHaveProperty('uploaded_by')
  })
  it('reuses paginated metadata selection and passes full selected IDs', async () => {
    const wrapper = await edit()
    const pickers = wrapper.findAllComponents(UploadTaxonomy)
    pickers[0].vm.$emit('update:modelValue', [{ id: 5, name: 'جديد' }]); pickers[1].vm.$emit('update:modelValue', [])
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.patch.mock.calls[0][1]).toMatchObject({ category_ids: [5], tag_ids: [] })
  })
  it('handles object permission rejection without closing or claiming success', async () => {
    api.patch.mockRejectedValue({ response: { status: 404 } })
    const wrapper = await edit(original, 'editor')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('غير متاح للتعديل')
    expect(wrapper.emitted('saved')).toBeUndefined()
  })
  it('focuses the notes field, cancels without writes and restores body scrolling', async () => {
    const previous = document.body.style.overflow
    const wrapper = await edit()
    expect(document.activeElement).toBe(wrapper.get('textarea').element)
    expect(document.body.style.overflow).toBe('hidden')
    await button(wrapper, 'إلغاء').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    expect(api.patch).not.toHaveBeenCalled()
    wrapper.unmount(); wrappers = []
    expect(document.body.style.overflow).toBe(previous)
  })
})
