import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount, flushPromises } from '@vue/test-utils'
import { api } from '../services/api'
import { sendFile } from '../services/uploads'
import MediaUpload from '../components/MediaUpload.vue'
import { useAuthStore } from '../stores/auth'
import { authGuard } from '../router'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, setCsrfToken: vi.fn() }))
const limits = { max_file_bytes: 10000, max_direct_bytes: 100, chunk_bytes: 4,
  max_bulk_files: 3, max_bulk_bytes: 10000, formats: { image: ['.jpg'] } }
beforeEach(() => { vi.resetAllMocks(); setActivePinia(createPinia()) })
const asset = { id: 1, processing_status: 'queue_failed', download_url: '/api/assets/1/download/' }

describe('upload transport', () => {
  it('sends a small multipart file with progress', async () => {
    api.post.mockImplementation(async (url, data, config) => {
      expect(data).toBeInstanceOf(FormData)
      config.onUploadProgress({ loaded: 3, total: 3 })
      return { data: { asset, duplicate: false } }
    })
    const progress = vi.fn()
    const result = await sendFile({ file: new File(['abc'], 'small.jpg') }, limits,
      { is_sensitive: false, notes: '' }, progress)
    expect(result.asset).toEqual(asset)
    expect(progress).toHaveBeenLastCalledWith(100)
  })
  it('chunks large files and completes a session', async () => {
    api.post.mockImplementation(async url => ({ data: url === 'uploads/' ? { id: 'session' } : { asset, duplicate: false } }))
    api.get.mockResolvedValue({ data: { offset: 0, state: 'receiving' } })
    api.patch.mockImplementation(async (url, blob, config) => ({ data: { offset: Number(config.headers['Upload-Offset']) + blob.size } }))
    const item = { file: new File(['123456789'], 'large.jpg') }
    await sendFile(item, limits, { is_sensitive: false }, vi.fn())
    expect(item.sessionId).toBe('session')
    expect(api.patch).toHaveBeenCalledTimes(3)
    expect(api.patch.mock.calls.map(call => call[2].headers['Upload-Offset'])).toEqual(['0', '4', '8'])
    expect(api.post).toHaveBeenLastCalledWith('uploads/session/complete/', {}, { timeout: 0 })
  })
  it('resumes from the server offset after a lost response', async () => {
    api.get.mockResolvedValue({ data: { offset: 4, state: 'receiving' } })
    api.patch.mockResolvedValue({ data: { offset: 8 } })
    api.post.mockResolvedValue({ data: { asset, duplicate: true } })
    const item = { file: new File(['12345678'], 'large.jpg'), sessionId: 'existing' }
    const result = await sendFile(item, limits, {}, vi.fn())
    expect(api.patch).toHaveBeenCalledOnce()
    expect(api.patch.mock.calls[0][2].headers['Upload-Offset']).toBe('4')
    expect(result.duplicate).toBe(true)
  })
  it('recovers an already completed session without resending bytes', async () => {
    api.get.mockResolvedValue({ data: { state: 'complete' } })
    api.post.mockResolvedValue({ data: { asset, duplicate: false } })
    await sendFile({ file: new File(['12345678'], 'large.jpg'), sessionId: 'existing' }, limits, {}, vi.fn())
    expect(api.patch).not.toHaveBeenCalled()
  })
  it('rejects oversized files before sending requests', async () => {
    await expect(sendFile({ file: new File(['12345'], 'x.jpg') }, { ...limits, max_file_bytes: 2 }, {}, vi.fn())).rejects.toThrow()
    expect(api.post).not.toHaveBeenCalled()
  })
})

describe('Arabic upload interface', () => {
  it('loads allowed formats, accepts multiple files and shows saved/duplicate feedback', async () => {
    api.get.mockResolvedValue({ data: limits })
    api.post.mockResolvedValueOnce({ data: { asset, duplicate: false } })
      .mockResolvedValueOnce({ data: { asset: { ...asset, id: 2 }, duplicate: true } })
    const wrapper = mount(MediaUpload, { global: { plugins: [createPinia()] } })
    await flushPromises()
    const input = wrapper.get('input[type="file"]')
    Object.defineProperty(input.element, 'files', { value: [new File(['abc'], 'first.jpg'), new File(['def'], 'second.jpg')] })
    await input.trigger('change')
    const uploadButton = wrapper.findAll('button').find(button => button.text() === 'رفع الملفات المحددة')
    await uploadButton.trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('تم حفظ الملف')
    expect(wrapper.emitted('uploaded')).toHaveLength(2)
    expect(wrapper.emitted('uploaded')[0][0].id).toBe(asset.id)
    expect(wrapper.text()).toContain('ملف مطابق موجود بالفعل')
    expect(wrapper.text()).toContain('خدمة المعالجة غير متاحة')
    expect(wrapper.findAll('a').some(link => link.attributes('href') === '/api/assets/1/download/')).toBe(true)
    api.post.mockResolvedValueOnce({ data: { ...asset, processing_status: 'pending' } })
    await wrapper.findAll('button').find(button => button.text() === 'إعادة معالجة الملف').trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('assets/1/process/')
    expect(wrapper.text()).toContain('بانتظار المعالجة')
    wrapper.unmount()
  })
  it('shows a retryable settings error without an invented queue', async () => {
    api.get.mockRejectedValue(new Error('offline'))
    const wrapper = mount(MediaUpload, { global: { plugins: [createPinia()] } })
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تحميل')
    expect(wrapper.find('input[type="file"]').exists()).toBe(false)
    wrapper.unmount()
  })
  it('handles drag-and-drop validation and network upload errors', async () => {
    api.get.mockResolvedValue({ data: limits })
    api.post.mockRejectedValue({ response: { status: 503 } })
    const wrapper = mount(MediaUpload, { global: { plugins: [createPinia()] } })
    await flushPromises()
    await wrapper.get('.border-dashed').trigger('drop', { dataTransfer: { files: [new File(['abc'], 'valid.jpg')] } })
    await wrapper.findAll('button').find(button => button.text() === 'رفع الملفات المحددة').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('التخزين غير متاح')
    expect(wrapper.text()).toContain('إعادة محاولة الرفع')
    wrapper.unmount()
  })
  it('blocks viewers at navigation and allows editors', async () => {
    const auth = useAuthStore()
    auth.user = { role: 'viewer' }; auth.hydrated = true
    expect(await authGuard({ meta: { requiresAuth: true, editor: true } })).toEqual({ name: 'profile' })
    auth.user = { role: 'editor' }
    expect(await authGuard({ meta: { requiresAuth: true, editor: true } })).toBe(true)
  })
})
