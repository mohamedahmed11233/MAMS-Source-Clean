import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount, flushPromises } from '@vue/test-utils'
import { api } from '../services/api'
import { sendFile } from '../services/uploads'
import { droppedFiles } from '../services/contextUploads'
import { useAuthStore } from '../stores/auth'
import MediaUpload from '../components/MediaUpload.vue'
import UploadTaxonomy from '../components/UploadTaxonomy.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, setCsrfToken: vi.fn() }))
const limits = { max_file_bytes: 100, max_direct_bytes: 20, chunk_bytes: 4, max_bulk_files: 5, max_bulk_bytes: 50, formats: { image: ['.jpg', '.png'], video: ['.mp4'] } }
const saved = { id: 14, processing_status: 'ready', download_url: '/api/assets/14/download/' }
const page = results => ({ data: { results, next: null, previous: null } })
const wrappers = []
let pinia
beforeEach(() => {
  sessionStorage.clear()
  vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia)
  useAuthStore().user = { id: 2, role: 'editor' }
  api.get.mockResolvedValue({ data: limits })
  api.post.mockResolvedValue({ data: { asset: saved, duplicate: false } })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()); vi.useRealTimers() })
async function render(props = {}) {
  const wrapper = mount(MediaUpload, { props: { standalone: true, ...props }, global: { plugins: [pinia] } })
  wrappers.push(wrapper); await flushPromises(); return wrapper
}
async function select(wrapper, files) {
  Object.defineProperty(wrapper.get('input[type="file"]').element, 'files', { value: files, configurable: true })
  await wrapper.get('input[type="file"]').trigger('change')
}
const file = (text = 'abc', name = 'field.jpg') => new File([text], name)
function button(wrapper, text) { return wrapper.findAll('button').find(item => item.text().includes(text)) }
async function upload(wrapper) { await button(wrapper, 'رفع الملفات المحددة').trigger('click'); await flushPromises() }

describe('upload into a project or occurrence', () => {
  it('links a batch including a matching asset without changing the date', async () => {
    const target = 'occurrences/20/link-assets/'
    api.post.mockResolvedValueOnce({ data: { asset: saved, duplicate: false } })
      .mockResolvedValueOnce({ data: { asset: { ...saved, id: 19 }, duplicate: true } })
      .mockResolvedValueOnce({ data: { linked: [14, 19] } })
    const wrapper = await render({ standalone: false, projectId: 5, occurrenceId: 20, contextLabel: 'WF-TEST مجلد' })
    await select(wrapper, [file('aaa', 'WF-TEST أ.jpg'), file('bbb', 'WF-TEST ب.jpg')])
    await upload(wrapper)
    expect(api.post.mock.calls.map(([url]) => url)).toEqual(['assets/upload/', 'assets/upload/', target])
    expect(api.post).toHaveBeenNthCalledWith(3, target, { asset_ids: [14, 19] })
    expect(api.post.mock.calls[0][1].has('capture_date')).toBe(false)
    expect(wrapper.emitted('uploaded').map(([asset]) => asset.id)).toEqual([14, 19])
    expect(wrapper.emitted('links-updated')).toHaveLength(1)
    expect(wrapper.get('.upload-summary').text()).toContain('1 ملفات جديدة اترفعت واتربطت')
    expect(wrapper.get('.upload-summary').text()).toContain('1 أصول مطابقة اتربطت')
  })

  it('queues more than twenty files, renders a page, and caps concurrent transfers at three', async () => {
    let pending = 0, peak = 0, sent = 0
    const release = []
    api.post.mockImplementation(async (url, data) => {
      if (url.endsWith('link-assets/')) return { data: { linked: data.asset_ids } }
      pending++; peak = Math.max(peak, pending)
      if (pending > 3) throw new Error('Too much concurrency')
      const id = ++sent
      await new Promise(resolve => release.push(resolve))
      pending--
      return { data: { asset: { ...saved, id }, duplicate: false } }
    })
    const wrapper = await render({ occurrenceId: 20 })
    await select(wrapper, Array.from({ length: 30 }, (_, index) => file('abc', `WF-TEST ${index}.jpg`)))
    expect(wrapper.findAll('.upload-file-row')).toHaveLength(25)
    expect(wrapper.get('input[webkitdirectory]').exists()).toBe(true)
    await upload(wrapper)
    for (let round = 0; round < 10; round++) {
      expect(release).toHaveLength(3)
      release.splice(0).forEach(resolve => resolve())
      await flushPromises()
    }
    expect(wrapper.get('.upload-summary').text()).toContain('30 ملفات جديدة اترفعت واتربطت')
    expect(sent).toBe(30)
    expect(peak).toBe(3)
    expect(api.post.mock.calls.filter(([url]) => url.endsWith('link-assets/')).map(([, data]) => data.asset_ids.length)).toEqual([12, 12, 6])
  })

  it('reads recursive folder drops, including directories with several batches of entries', async () => {
    const entry = name => ({ isFile: true, file: resolve => resolve(file('abc', name)) })
    const directory = (...pages) => ({ isDirectory: true, createReader: () => ({ readEntries: resolve => resolve(pages.shift() || []) }) })
    const result = await droppedFiles({ files: [], items: [{ kind: 'file', webkitGetAsEntry: () =>
      directory([entry('WF-TEST a.jpg')], [directory([entry('WF-TEST b.jpg')]), entry('WF-TEST c.jpg')]),
    }] })
    expect(result.files.map(item => item.name)).toEqual(['WF-TEST a.jpg', 'WF-TEST b.jpg', 'WF-TEST c.jpg'])
    expect(result.unreadable).toBe(0)
  })

  it('reports unsupported, empty and oversized files before sending', async () => {
    const wrapper = await render({ occurrenceId: 20 })
    await select(wrapper, [file('abc', 'WF-TEST a.txt'), file('', 'WF-TEST b.jpg'), file('a'.repeat(101), 'WF-TEST c.jpg')])
    const summary = wrapper.get('.upload-summary').text()
    for (const reason of ['نوع غير مدعوم', 'ملف فارغ', 'أكبر من الحد المسموح']) expect(summary).toContain(reason)
    expect(api.post).not.toHaveBeenCalled()
  })

  it('offers explicitly reselecting only pending files after reloading the contextual uploader', async () => {
    const completed = file('aaa', 'WF-TEST done.jpg'), remaining = file('bbb', 'WF-TEST left.jpg')
    const wrapper = await render({ occurrenceId: 21 })
    api.post.mockResolvedValueOnce({ data: { asset: saved } })
      .mockRejectedValueOnce({ response: { status: 400 } })
      .mockResolvedValueOnce({ data: { linked: [14] } })
    await select(wrapper, [completed, remaining])
    await upload(wrapper)
    wrappers.pop().unmount()
    const reloaded = await render({ occurrenceId: 21 })
    expect(reloaded.get('.upload-resume pre').text()).toBe('WF-TEST left.jpg')
    await reloaded.get('.upload-resume input').setValue(true)
    await select(reloaded, [completed, remaining])
    expect(reloaded.findAll('.upload-file-row')).toHaveLength(1)
    expect(reloaded.get('.upload-file-row').text()).toContain('WF-TEST left.jpg')
  })

  it('keeps link failures separate from upload and processing, and retries only the link', async () => {
    const queued = { ...saved, processing_status: 'queue_failed' }
    api.post.mockResolvedValueOnce({ data: { asset: queued, duplicate: false } })
      .mockRejectedValueOnce({ response: { status: 403 } })
      .mockResolvedValueOnce({ data: { linked: [14] } })
    const wrapper = await render({ projectId: 5 })
    await select(wrapper, [file('abc', 'WF-TEST صالح.jpg'), file('', 'WF-TEST فارغ.jpg')])
    await upload(wrapper)
    expect(wrapper.get('.upload-file-row').text()).toContain('اترفع ومتربطش')
    expect(wrapper.get('.upload-file-row').text()).toContain('خدمة المعالجة غير متاحة')
    expect(wrapper.get('.upload-summary').text()).toContain('0 فشل رفعها · 1 لم تُربط')
    expect(wrapper.get('.upload-summary').text()).toContain('1 تم تخطيها')
    expect(wrapper.emitted('links-updated')).toBeUndefined()
    await button(wrapper, 'إعادة محاولة الربط').trigger('click')
    await flushPromises()
    expect(api.post.mock.calls.map(([url]) => url)).toEqual(['assets/upload/', 'projects/5/link-assets/', 'projects/5/link-assets/'])
    expect(wrapper.get('.upload-file-row').text()).toContain('اترفع واتربط')
    expect(wrapper.emitted('links-updated')).toHaveLength(1)
  })

  it('inherits restricted uploads and optional metadata without requesting a date', async () => {
    useAuthStore().user = { id: 1, role: 'administrator' }
    api.post.mockResolvedValueOnce({ data: { asset: saved, duplicate: false } })
      .mockResolvedValueOnce({ data: { linked: [14] } })
    const wrapper = await render({
      projectId: 5, requiredSensitive: true, contextLabel: 'WF-TEST مشروع مقيّد',
      initialMetadata: { notes: 'WF-TEST ملاحظة', tags: [{ id: 7 }], categories: [{ id: 8 }] },
    })
    expect(wrapper.get('.upload-heading').text()).toContain('رفع مقيّد')
    expect(wrapper.find('input[type="datetime-local"]').exists()).toBe(false)
    expect(wrapper.get('.upload-sensitive input').element.checked).toBe(true)
    expect(wrapper.get('.upload-sensitive input').element.disabled).toBe(true)
    await select(wrapper, [file('abc', 'WF-TEST مقيّد.jpg')])
    await upload(wrapper)
    const body = api.post.mock.calls[0][1]
    expect(body.get('is_sensitive')).toBe('true')
    expect(body.get('notes')).toBe('WF-TEST ملاحظة')
    expect(body.getAll('tag_ids')).toEqual(['7'])
    expect(body.getAll('category_ids')).toEqual(['8'])
    expect(body.has('capture_date')).toBe(false)
  })

  it('can restart a context upload after its chunk session expires', async () => {
    api.get.mockImplementation(async url => ({ data: url === 'upload-limits/' ? limits
      : url === 'uploads/expired/' ? { state: 'receiving', expires_at: '2000-01-01T00:00:00Z' }
        : { state: 'receiving', offset: 0 } }))
    api.post.mockResolvedValueOnce({ data: { id: 'expired' } })
      .mockResolvedValueOnce({ data: { state: 'cancelled' } })
      .mockResolvedValueOnce({ data: { id: 'replacement' } })
      .mockResolvedValueOnce({ data: { asset: saved } })
      .mockResolvedValueOnce({ data: { linked: [14] } })
    api.patch.mockResolvedValueOnce({ data: { offset: 4 } }).mockResolvedValueOnce({ data: { offset: 6 } })
    const wrapper = await render({ occurrenceId: 20 })
    await select(wrapper, [file('abcdef', 'WF-TEST انتهاء.jpg')])
    await upload(wrapper)
    expect(wrapper.get('.upload-summary').text()).toContain('1 فشل رفعها')
    await button(wrapper, 'بدء رفع الملف من جديد').trigger('click')
    await flushPromises()
    expect(api.post.mock.calls.map(([url]) => url)).toEqual([
      'uploads/', 'uploads/expired/cancel/', 'uploads/', 'uploads/replacement/complete/', 'occurrences/20/link-assets/',
    ])
    expect(wrapper.get('.upload-summary').text()).toContain('1 ملفات جديدة اترفعت واتربطت')
  })

  it('keeps standalone uploads separate from project linking', async () => {
    const wrapper = await render()
    await select(wrapper, [file('abc', 'WF-TEST المكتبة.jpg')])
    await upload(wrapper)
    expect(api.post.mock.calls.map(([url]) => url)).toEqual(['assets/upload/'])
    expect(wrapper.emitted('links-updated')).toBeUndefined()
  })
})

describe('acknowledged upload transport', () => {
  it('forwards every supported metadata field in multipart without readonly fields', async () => {
    let body
    api.post.mockImplementation(async (_, data) => { body = data; return { data: { asset: saved, duplicate: false } } })
    await sendFile({ file: file() }, limits, { notes: 'ملاحظات', is_sensitive: true, capture_date: '2026-11-28T09:00:00Z', tag_ids: [1, 2], category_ids: [3] }, vi.fn())
    expect(body.get('capture_date')).toBe('2026-11-28T09:00:00Z')
    expect(body.getAll('tag_ids')).toEqual(['1', '2'])
    expect(body.getAll('category_ids')).toEqual(['3'])
    expect(body.get('is_sensitive')).toBe('true')
    expect(body.get('notes')).toBe('ملاحظات')
    expect(body.has('uploaded_by')).toBe(false)
  })
  it('uses real direct transport progress and leaves unknown totals indeterminate', async () => {
    let finish, config
    api.post.mockImplementation((_, __, settings) => { config = settings; return new Promise(resolve => { finish = resolve }) })
    const item = { file: file() }, progress = vi.fn()
    const request = sendFile(item, limits, {}, progress)
    config.onUploadProgress({ loaded: 1 })
    expect(progress).toHaveBeenLastCalledWith(null)
    expect(item.progressKnown).toBe(false)
    config.onUploadProgress({ loaded: 2, total: 4 })
    expect(progress).toHaveBeenLastCalledWith(50)
    finish({ data: { asset: saved, duplicate: false } }); await request
    expect(progress).toHaveBeenLastCalledWith(100)
  })
  it('uses chunks when a configured multipart aggregate cap is smaller than the file', async () => {
    api.post.mockImplementation(async url => ({ data: url === 'uploads/' ? { id: 'session' } : { asset: saved } }))
    api.get.mockResolvedValue({ data: { state: 'receiving', offset: 0 } })
    api.patch.mockResolvedValue({ data: { offset: 3 } })
    await sendFile({ file: file() }, { ...limits, max_bulk_bytes: 2 }, {}, vi.fn())
    expect(api.post.mock.calls[0][0]).toBe('uploads/')
    expect(api.patch).toHaveBeenCalledOnce()
    expect(api.post.mock.calls.some(call => call[0] === 'assets/upload/')).toBe(false)
  })
  it('acknowledges chunks only after PATCH responses and explicitly completes', async () => {
    let finishChunk
    api.get.mockResolvedValue({ data: { state: 'receiving', offset: 0, expected_size: 8 } })
    api.post.mockImplementation(async url => ({ data: url === 'uploads/' ? { id: 'session' } : { asset: saved } }))
    api.patch.mockImplementationOnce(() => new Promise(resolve => { finishChunk = resolve })).mockResolvedValueOnce({ data: { offset: 8 } })
    const progress = vi.fn(), item = { file: file('12345678') }
    const request = sendFile(item, limits, { capture_date: '2026-11-28T09:00:00Z', tag_ids: [4] }, progress)
    await flushPromises()
    expect(progress.mock.calls.map(call => call[0])).toEqual([0])
    expect(api.patch.mock.calls[0][2].onUploadProgress).toBeUndefined()
    finishChunk({ data: { offset: 4 } }); await request
    expect(progress.mock.calls.map(call => call[0])).toEqual([0, 50, 100, 100])
    expect(item.acknowledgedBytes).toBe(8)
    expect(api.post).toHaveBeenCalledWith('uploads/', expect.objectContaining({ tag_ids: [4], capture_date: '2026-11-28T09:00:00Z' }))
    expect(api.post).toHaveBeenLastCalledWith('uploads/session/complete/', {}, { timeout: 0 })
  })
  it('reconciles a conflict but only resends bytes after a user retry', async () => {
    api.get.mockResolvedValueOnce({ data: { state: 'receiving', offset: 0 } }).mockResolvedValue({ data: { state: 'receiving', offset: 4 } })
    api.patch.mockRejectedValueOnce({ response: { status: 409 } }).mockResolvedValue({ data: { offset: 8 } })
    const item = { file: file('12345678'), sessionId: 'session' }, progress = vi.fn()
    await expect(sendFile(item, limits, {}, progress)).rejects.toMatchObject({ response: { status: 409 } })
    expect(api.patch).toHaveBeenCalledOnce()
    expect(item.acknowledgedBytes).toBe(4)
    await sendFile(item, limits, {}, progress)
    expect(api.patch.mock.calls[1][2].headers['Upload-Offset']).toBe('4')
  })
  it.each([
    [{ state: 'receiving', offset: 0, expires_at: '2000-01-01T00:00:00Z' }, 'انتهت صلاحية'],
    [{ state: 'cancelled', offset: 0 }, 'غير قابلة'],
    [{ state: 'receiving', offset: 0, expected_size: 10 }, 'حجم الملف'],
  ])('rejects expired/cancelled/mismatched sessions without more bytes', async (session, text) => {
    api.get.mockResolvedValue({ data: session })
    await expect(sendFile({ file: file('12345678'), sessionId: 'session' }, limits, {}, vi.fn())).rejects.toThrow(text)
    expect(api.patch).not.toHaveBeenCalled(); expect(api.post).not.toHaveBeenCalled()
  })
  it('rejects a stalled acknowledgment instead of looping or completing', async () => {
    api.get.mockResolvedValue({ data: { state: 'receiving', offset: 0 } })
    api.patch.mockResolvedValue({ data: { offset: 0 } })
    await expect(sendFile({ file: file('12345678'), sessionId: 'session' }, limits, {}, vi.fn())).rejects.toThrow('تأكيد')
    expect(api.patch).toHaveBeenCalledOnce(); expect(api.post).not.toHaveBeenCalled()
  })
})

describe('approved Upload screen', () => {
  it('loads real limits/formats, preserves RTL, and retries a settings error', async () => {
    api.get.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ data: limits })
    const wrapper = await render()
    expect(wrapper.get('[role="alert"]').text()).toContain('تحميل إعدادات')
    expect(wrapper.find('input[type="file"]').exists()).toBe(false)
    await button(wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises()
    expect(api.get).toHaveBeenCalledWith('upload-limits/')
    expect(wrapper.attributes('dir')).toBe('rtl')
    expect(wrapper.get('input[type="file"]').attributes('accept')).toBe('.jpg,.png,.mp4')
    expect(wrapper.text()).not.toMatch(/RAW|Proxy|18 ثانية/)
  })
  it('validates extensions, empty files, file size and queue count without discarding valid selections', async () => {
    const wrapper = await render()
    await select(wrapper, [file('', 'empty.jpg'), file('bad', 'raw.cr3'), file('a'.repeat(101), 'huge.jpg'), file('abc', 'valid.JPG')])
    expect(wrapper.text()).toContain('نوع الملف غير مفعّل')
    expect(wrapper.text()).toContain('حجم الملف غير مسموح')
    expect(wrapper.findAll('.upload-file-row')).toHaveLength(1)
    await select(wrapper, Array.from({ length: 5 }, () => file()))
    expect(wrapper.findAll('.upload-file-row')).toHaveLength(1)
    expect(wrapper.get('[role="alert"]').text()).toContain('5')
  })
  it('keeps successful results when a later sequential upload fails and retries only that file', async () => {
    api.post.mockResolvedValueOnce({ data: { asset: saved, duplicate: false } }).mockRejectedValueOnce({ response: { status: 503 } }).mockResolvedValue({ data: { asset: { ...saved, id: 15 } } })
    const wrapper = await render(); await select(wrapper, [file('abc', 'first.jpg'), file('def', 'second.jpg')]); await upload(wrapper)
    expect(wrapper.text()).toContain('اكتمل الرفع')
    expect(wrapper.text()).toContain('تعذر الرفع')
    expect(wrapper.emitted('uploaded')).toHaveLength(1)
    expect(api.post.mock.calls.every(call => call[0] === 'assets/upload/')).toBe(true)
    await button(wrapper, 'إعادة محاولة الرفع').trigger('click'); await flushPromises()
    expect(wrapper.emitted('uploaded')).toHaveLength(2)
    expect(api.post).toHaveBeenCalledTimes(3)
    expect(wrapper.find('a[href="/api/assets/14/download/"]').exists()).toBe(true)
  })
  it('clears stale completed transport progress before a manual retry', async () => {
    let finish
    api.post.mockImplementationOnce(async (_, __, config) => { config.onUploadProgress({ loaded: 3, total: 3 }); throw { response: { status: 503 } } })
      .mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const wrapper = await render(); await select(wrapper, [file()]); await upload(wrapper)
    await button(wrapper, 'إعادة محاولة الرفع').trigger('click'); await flushPromises()
    expect(wrapper.get('.upload-file-row').text()).toContain('جارٍ الرفع')
    expect(wrapper.get('.upload-file-row').text()).not.toContain('جارٍ تأكيد الحفظ')
    expect(wrapper.get('progress').attributes('value')).toBeUndefined()
    finish({ data: { asset: saved, duplicate: false } }); await flushPromises()
    expect(wrapper.text()).toContain('اكتمل الرفع')
  })
  it('counts a duplicate separately, links its existing asset and does not imply metadata merge', async () => {
    api.post.mockResolvedValue({ data: { asset: saved, duplicate: true } })
    const wrapper = await render(); await select(wrapper, [file()]); await upload(wrapper)
    expect(wrapper.text()).toContain('ملف مكرر')
    expect(wrapper.text()).toContain('لم تُدمج البيانات الجديدة')
    expect(wrapper.get('.upload-summary').text()).toContain('0 ملفات جديدة')
    expect(wrapper.get('a[href="/assets/14"]').text()).toBe('عرض في المكتبة')
    expect(wrapper.emitted('uploaded')[0][0]).toEqual(saved)
  })
  it('submits capture time, multiple labels, notes and Admin sensitivity using backend names', async () => {
    useAuthStore().user = { id: 1, role: 'administrator' }
    api.get.mockImplementation(url => url === 'upload-limits/' ? Promise.resolve({ data: limits }) : Promise.resolve(page([{ id: url === 'tags/' ? 5 : 6, name: url === 'tags/' ? 'تصوير' : 'ميدان' }])))
    const wrapper = await render()
    await button(wrapper, 'إعدادات الملفات').trigger('click')
    await wrapper.get('input[type="datetime-local"]').setValue('2026-11-28T10:30')
    await wrapper.get('textarea').setValue('ملاحظات الدفعة')
    await wrapper.get('input[type="checkbox"]').setValue(true)
    for (const picker of wrapper.findAllComponents(UploadTaxonomy)) {
      await picker.get('.upload-picker-trigger').trigger('click'); await flushPromises()
      await picker.get('input[type="checkbox"]').setValue(true)
    }
    await select(wrapper, [file()]); await upload(wrapper)
    const data = api.post.mock.calls[0][1]
    expect(data.get('capture_date')).toBe(new Date('2026-11-28T10:30').toISOString())
    expect(data.get('notes')).toBe('ملاحظات الدفعة')
    expect(data.getAll('tag_ids')).toEqual(['5'])
    expect(data.getAll('category_ids')).toEqual(['6'])
    expect(data.get('is_sensitive')).toBe('true')
    expect(api.post.mock.calls.some(call => /projects|versions/.test(call[0]))).toBe(false)
    expect(wrapper.text()).toContain('ربط الأصول بالمشروعات خطوة منفصلة')
  })
  it('enforces sensitive presentation for Admin and blocks Editor in a restricted workflow', async () => {
    const blocked = await render({ requiredSensitive: true })
    expect(blocked.text()).toContain('اطلب من مدير النظام')
    expect(blocked.find('input[type="file"]').exists()).toBe(false)
    useAuthStore().user = { id: 1, role: 'administrator' }
    const wrapper = await render({ requiredSensitive: true })
    expect(wrapper.get('input[type="checkbox"]').element.checked).toBe(true)
    expect(wrapper.get('input[type="checkbox"]').element.disabled).toBe(true)
    await select(wrapper, [file()]); await upload(wrapper)
    expect(api.post.mock.calls[0][1].get('is_sensitive')).toBe('true')
  })
  it('does not expose the sensitive control to Editors and retains backend permission errors', async () => {
    api.post.mockRejectedValue({ response: { status: 403 } })
    const wrapper = await render()
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    await select(wrapper, [file()]); await upload(wrapper)
    expect(wrapper.get('[role="alert"]').text()).toContain('لا توجد صلاحية')
    expect(wrapper.emitted('uploaded')).toBeUndefined()
  })
  it('polls processing states after acceptance without processing percentages or fake readiness', async () => {
    const pending = { ...saved, processing_status: 'pending' }
    api.post.mockResolvedValue({ data: { asset: pending } })
    api.get.mockImplementation(url => Promise.resolve({ data: url === 'upload-limits/' ? limits : saved }))
    const wrapper = await render(); vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await select(wrapper, [file()]); await upload(wrapper)
    expect(wrapper.text()).toContain('بانتظار المعالجة')
    expect(wrapper.find('progress').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(3000); await flushPromises()
    expect(api.get).toHaveBeenCalledWith('assets/14/')
    expect(wrapper.text()).toContain('اكتملت معالجة الملف')
  })
  it('retains accepted state after a poll failure and lets the user refresh', async () => {
    api.post.mockResolvedValue({ data: { asset: { ...saved, processing_status: 'processing' } } })
    api.get.mockResolvedValueOnce({ data: limits }).mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ data: saved })
    const wrapper = await render(); vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await select(wrapper, [file()]); await upload(wrapper)
    await vi.advanceTimersByTimeAsync(3000); await flushPromises()
    expect(wrapper.text()).toContain('تعذر تحديث حالة المعالجة')
    expect(wrapper.text()).toContain('اكتمل الرفع')
    await button(wrapper, 'تحديث الحالة').trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('اكتملت معالجة الملف')
  })
  it('retries queue failure through process without reuploading bytes', async () => {
    api.post.mockResolvedValueOnce({ data: { asset: { ...saved, processing_status: 'queue_failed' } } }).mockResolvedValueOnce({ data: { ...saved, processing_status: 'pending' } })
    const wrapper = await render(); await select(wrapper, [file()]); await upload(wrapper)
    await button(wrapper, 'إعادة معالجة الملف').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('assets/14/process/')
    expect(wrapper.text()).toContain('بانتظار المعالجة')
    expect(wrapper.emitted('uploaded')).toHaveLength(1)
  })
  it('cancels an unfinished session on removal but never cancels a committed file', async () => {
    api.post.mockImplementation(async url => ({ data: url === 'uploads/' ? { id: 'session' } : { state: 'cancelled' } }))
    api.get.mockImplementation(url => Promise.resolve({ data: url === 'upload-limits/' ? limits : { state: 'receiving', offset: 0 } }))
    api.patch.mockRejectedValue({ response: { status: 503 } })
    const wrapper = await render(); await select(wrapper, [file('12345678')]); await upload(wrapper)
    await wrapper.get('.upload-remove').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('uploads/session/cancel/')
    expect(wrapper.findAll('.upload-file-row')).toHaveLength(0)
    api.post.mockResolvedValue({ data: { asset: saved, duplicate: true } })
    await select(wrapper, [file()]); await upload(wrapper)
    api.post.mockClear()
    await wrapper.get('.upload-remove').trigger('click'); await flushPromises()
    expect(api.post).not.toHaveBeenCalled()
  })
  it('explains expired sessions and offers removal rather than an endless retry', async () => {
    api.post.mockResolvedValue({ data: { id: 'session' } })
    api.get.mockImplementation(url => Promise.resolve({ data: url === 'upload-limits/' ? limits : { state: 'receiving', offset: 0, expires_at: '2000-01-01T00:00:00Z' } }))
    const wrapper = await render(); await select(wrapper, [file('12345678')]); await upload(wrapper)
    expect(wrapper.text()).toContain('انتهت صلاحية')
    expect(button(wrapper, 'إعادة محاولة الرفع')).toBeUndefined()
    expect(wrapper.get('.upload-remove').exists()).toBe(true)
  })
  it('keeps taxonomy selections across pages, including unused labels from taxonomy APIs', async () => {
    api.get.mockResolvedValueOnce({ data: { results: [{ id: 1, name: 'الأول' }], next: '/api/tags/?page=2' } }).mockResolvedValueOnce(page([{ id: 2, name: 'الثاني' }]))
    const wrapper = mount(UploadTaxonomy, { props: { kind: 'tags', label: 'الوسوم', modelValue: [] } }); wrappers.push(wrapper)
    await wrapper.get('button').trigger('click'); await flushPromises()
    await wrapper.get('input').setValue(true)
    await wrapper.setProps({ modelValue: wrapper.emitted('update:modelValue')[0][0] })
    await button(wrapper, 'التالي').trigger('click'); await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith('tags/', { params: { page: 2 } })
    expect(wrapper.text()).toContain('الأول')
    await wrapper.get('input').setValue(true)
    expect(wrapper.emitted('update:modelValue').at(-1)[0].map(item => item.id)).toEqual([1, 2])
  })
})
