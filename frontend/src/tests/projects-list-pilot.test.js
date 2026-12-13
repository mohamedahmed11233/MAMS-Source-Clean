import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import WorkflowsView from '../views/WorkflowsView.vue'
vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn() }, setCsrfToken: vi.fn() }))
const record = (id = 1, extra = {}) => ({ id, name: `مشروع فعلي ${id}`, project_type: 'ongoing', status: 'active', is_sensitive: false, ...extra })
const response = (results = [], count = results.length, extra = {}) => ({ data: { results, count, next: null, previous: null, ...extra } })
let pinia, wrappers
beforeEach(() => {
  vi.resetAllMocks(); wrappers = []; pinia = createPinia(); setActivePinia(pinia)
  useAuthStore().user = { role: 'administrator' }
  api.get.mockResolvedValue(response([record()])); api.post.mockResolvedValue({ data: record(7) })
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
async function render(path = '/workflows') {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/workflows', component: WorkflowsView }, { path: '/projects/:id/workflow', component: { template: '<div />' } }] })
  await router.push(path); await router.isReady()
  const wrapper = mount(WorkflowsView, { attachTo: document.body, global: { plugins: [pinia, router] } }); wrappers.push(wrapper); await flushPromises(); return { wrapper, router }
}
const button = (wrapper, text) => wrapper.findAll('button').find(item => item.text().trim() === text)
const number = value => Number(value).toLocaleString('ar-EG')

describe('Projects List approved design', () => {
  it('shows only real project fields, type/status badges and the sensitive lock', async () => {
    api.get.mockResolvedValue(response([record(1, { project_type: 'recurring_occasion', is_sensitive: true }), record(2, { project_type: 'one_time', status: 'archived' }), record(3)]))
    const { wrapper } = await render()
    expect(wrapper.get('section').attributes('dir')).toBe('rtl')
    expect(wrapper.get('h1').text()).toBe('المشاريع')
    expect(wrapper.findAll('.projects-card')).toHaveLength(3)
    expect(wrapper.text()).toContain('مشروع متكرر'); expect(wrapper.text()).toContain('مشروع لمرة واحدة'); expect(wrapper.text()).toContain('مشروع مستمر')
    expect(wrapper.findAll('.projects-lock')).toHaveLength(1)
    expect(wrapper.findAll('.projects-status').map(item => item.text())).toEqual(['نشط', 'مؤرشف', 'نشط'])
    expect(wrapper.find('a[href="/projects/1/workflow"]').exists()).toBe(true)
    expect(wrapper.find('img').exists()).toBe(false)
  })
  it('takes the header count and displayed range from the same API result', async () => {
    api.get.mockResolvedValue(response([record(51), record(52)], 52, { previous: '/api/projects/?page=1' }))
    const { wrapper } = await render('/workflows?page=2')
    expect(wrapper.get('.projects-count').text()).toBe(`${number(52)} مشروع`)
    expect(wrapper.get('.projects-pagination').text()).toContain(`عرض ${number(51)}–${number(52)} من ${number(52)}`)
    expect(api.get).toHaveBeenCalledWith('projects/', { params: { page: '2' } })
    expect(button(wrapper, 'التالي').element.disabled).toBe(true)
    expect(button(wrapper, 'السابق').element.disabled).toBe(false)
  })
  it('uses server pagination rather than inventing a nine-project API page', async () => {
    api.get.mockResolvedValue(response(Array.from({ length: 50 }, (_, index) => record(index + 1)), 51, { next: '/api/projects/?page=2' }))
    const { wrapper, router } = await render(); expect(wrapper.findAll('.projects-card')).toHaveLength(50)
    api.get.mockResolvedValue(response([record(51)], 51, { previous: '/api/projects/?page=1' }))
    await button(wrapper, 'التالي').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.page).toBe('2')
    expect(wrapper.get('.projects-pagination').text()).toContain(`عرض ${number(51)}–${number(51)} من ${number(51)}`)
  })
  it('has a true zero-project state with no sample cards', async () => {
    api.get.mockResolvedValue(response()); const { wrapper } = await render()
    expect(wrapper.text()).toContain('لا توجد مشاريع متاحة'); expect(wrapper.find('.projects-card').exists()).toBe(false)
    expect(wrapper.get('.projects-count').text()).toBe(`${number(0)} مشروع`)
    expect(wrapper.get('.projects-pagination').text()).toContain(`عرض ${number(0)} من ${number(0)}`)
  })
  it('hides creation for Viewer while keeping project navigation', async () => {
    useAuthStore().user = { role: 'viewer' }; const { wrapper } = await render()
    expect(wrapper.find('form').exists()).toBe(false)
    expect(button(wrapper, 'مشروع جديد')).toBeUndefined()
    expect(wrapper.find('.projects-card').exists()).toBe(true)
    expect(api.post).not.toHaveBeenCalled()
  })
  it('opens/closes the existing creation flow from the primary button', async () => {
    const { wrapper } = await render(); const form = wrapper.get('form')
    expect(form.isVisible()).toBe(false)
    await wrapper.get('button[aria-controls="project-create-form"]').trigger('click')
    expect(form.isVisible()).toBe(true)
    await form.trigger('keydown', { key: 'Escape' }); expect(form.isVisible()).toBe(false)
  })
  it('creates through the existing contract then opens project details', async () => {
    const { wrapper, router } = await render()
    await wrapper.get('button[aria-controls="project-create-form"]').trigger('click')
    await wrapper.get('form input').setValue('مشروع جديد فعلي'); await wrapper.get('form select').setValue('recurring_occasion'); await wrapper.get('input[type=checkbox]').setValue(true)
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('projects/', { name: 'مشروع جديد فعلي', project_type: 'recurring_occasion', is_sensitive: true })
    expect(router.currentRoute.value.path).toBe('/projects/7/workflow')
  })
  it('does not offer sensitive classification to Editor', async () => {
    useAuthStore().user = { role: 'editor' }; const { wrapper } = await render()
    expect(wrapper.find('input[type=checkbox]').exists()).toBe(false)
    await wrapper.get('form input').setValue('مشروع محرر'); await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('projects/', expect.objectContaining({ is_sensitive: false }))
  })
  it('keeps failed creation inputs and the existing cards intact', async () => {
    api.post.mockRejectedValue({ response: { status: 400 } }); const { wrapper } = await render()
    await wrapper.get('button[aria-controls="project-create-form"]').trigger('click'); await wrapper.get('form input').setValue('اسم محفوظ'); await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(wrapper.get('form input').element.value).toBe('اسم محفوظ')
    expect(wrapper.get('form [role=alert]').text()).toContain('تعذر تنفيذ الإجراء')
    expect(wrapper.findAll('.projects-card')).toHaveLength(1)
  })
  it('blocks duplicate creation while a write is in flight', async () => {
    let finish; api.post.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await render(); await wrapper.get('form input').setValue('مشروع'); await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit')
    expect(api.post).toHaveBeenCalledTimes(1); finish({ data: record(7) }); await flushPromises()
  })
  it('shows loading without stale totals and recovers from API errors', async () => {
    let finish; api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await render(); expect(wrapper.get('[role=status]').text()).toContain('جارٍ تحميل المشاريع'); expect(wrapper.find('.projects-count').exists()).toBe(false)
    finish(response([record()])); await flushPromises(); expect(wrapper.find('.projects-count').exists()).toBe(true)
    api.get.mockRejectedValueOnce(new Error('offline')); api.get.mockResolvedValueOnce(response([record()], 2, { next: '/api/projects/?page=2' }))
    // A fresh failed page must not display a previous count or fictitious empty state.
    const second = await render('/workflows?page=2'); expect(second.wrapper.find('.projects-count').exists()).toBe(false)
    expect(second.wrapper.get('[role=alert]').text()).toContain('تعذر تحميل المشاريع')
    await button(second.wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises(); expect(second.wrapper.find('.projects-card').exists()).toBe(true)
  })
  it('ignores late responses after leaving the list', async () => {
    let finish; api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await render(); wrapper.unmount(); finish(response([record()])); await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(1)
  })
})
