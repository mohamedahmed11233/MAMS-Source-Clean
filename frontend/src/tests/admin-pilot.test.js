import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { authGuard, routes } from '../router'
import { useAuthStore } from '../stores/auth'
import App from '../App.vue'
import SecurityView from '../views/SecurityView.vue'
import AssetPicker from '../components/AssetPicker.vue'

vi.mock('../services/api', async original => ({ ...await original(), api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }))
const listing = results => ({ data: { results, count: results.length, next: null } })
const term = { id: 7, name: 'التوثيق', description: 'مواد التوثيق', is_sensitive: false }
let pinia, wrappers
beforeEach(() => {
  vi.resetAllMocks()
  pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = { id: 1, username: 'admin', role: 'administrator' }
  useAuthStore().hydrated = true
  wrappers = []
  api.get.mockResolvedValue(listing([]))
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
async function render(tab) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(tab === 'users' ? '/users' : `/security${tab ? '?tab=' + tab : ''}`)
  await router.isReady()
  const wrapper = mount(SecurityView, { global: { plugins: [pinia, router] } })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}
const button = (wrapper, text) => wrapper.findAll('button').find(button => button.text() === text)

it('uses API counts on the overview and navigates to taxonomy without sample metrics', async () => {
  api.get.mockImplementation(url => url === 'categories/' ? Promise.resolve(listing([term])) : Promise.resolve(listing([])))
  const { wrapper, router } = await render()
  expect(wrapper.text()).toContain('1 تصنيف')
  await wrapper.findAll('.admin-overview-card').find(card => card.text().includes('التصنيفات')).trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.query).toEqual({ tab: 'categories' })
  expect(wrapper.get('tbody').text()).toContain(term.name)
  const nav = wrapper.get('nav[aria-label="أقسام الإدارة"]')
  expect(nav.get('a[aria-current="page"]').attributes('href')).toBe('/security?tab=categories')
  expect(nav.get('a[href="/system-status"]').text()).toContain('حالة النظام')
  expect(nav.find('a[href="/profile"]').exists()).toBe(false)
  expect(wrapper.text()).not.toContain('عدد الاستخدامات')
})

it.each(['tags', 'categories'])('creates, edits and confirms recycling in %s using existing fields', async kind => {
  api.get.mockResolvedValue(listing([term]))
  api.post.mockResolvedValue({ data: term })
  api.patch.mockResolvedValue({ data: term })
  api.delete.mockResolvedValue({ status: 204 })
  const { wrapper } = await render(kind)
  await wrapper.get('.admin-heading button').trigger('click')
  await wrapper.get('form input').setValue('جديد')
  await wrapper.get('form textarea').setValue('الوصف')
  await wrapper.get('form input[type=checkbox]').setValue(true)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(api.post).toHaveBeenCalledWith(`${kind}/`, { name: 'جديد', description: 'الوصف', is_sensitive: true })
  await button(wrapper, 'تعديل').trigger('click')
  await wrapper.get('form input').setValue('معدّل')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(api.patch).toHaveBeenCalledWith(`${kind}/7/`, { name: 'معدّل', description: term.description, is_sensitive: false })
  await button(wrapper, 'نقل إلى السلة').trigger('click')
  expect(api.delete).not.toHaveBeenCalled()
  await button(wrapper, 'تأكيد النقل للسلة').trigger('click')
  await flushPromises()
  expect(api.delete).toHaveBeenCalledWith(`${kind}/7/`)
})

it('retains taxonomy input on validation failure and allows a deliberate retry', async () => {
  api.post.mockRejectedValue({ response: { status: 400, data: { name: ['exists'] } } })
  const { wrapper } = await render('tags')
  await wrapper.get('.admin-heading button').trigger('click')
  await wrapper.get('form input').setValue('اسم مكرر')
  await wrapper.get('form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('form input').element.value).toBe('اسم مكرر')
  expect(wrapper.get('[role=alert]').text()).toContain('مستخدمًا بالفعل')
})

it('redirects the old admin health URL to the canonical page and checks each service once', async () => {
  api.get.mockImplementation(url => Promise.resolve({ data: url === 'health/live/'
    ? { status: 'ok' } : url === 'health/ready/'
      ? { status: 'degraded', checks: { database: 'unavailable', redis: 'ok' } }
      : { results: [] } }))
  const router = createRouter({ history: createMemoryHistory(), routes })
  router.beforeEach(authGuard)
  await router.push('/security?tab=health')
  const wrapper = mount(App, { global: { plugins: [pinia, router] } })
  wrappers.push(wrapper)
  await flushPromises()
  expect(router.currentRoute.value.path).toBe('/system-status')
  expect(wrapper.find('.admin-nav').exists()).toBe(false)
  const panels = wrapper.findAll('.system-service')
  expect(panels[0].text()).toContain('متصل')
  expect(panels[1].text()).toContain('غير متاح')
  expect(panels[2].text()).toContain('متصل')
  expect(api.get.mock.calls.filter(([url]) => url === 'health/live/')).toHaveLength(1)
  expect(api.get.mock.calls.filter(([url]) => url === 'health/ready/')).toHaveLength(1)
})

it('clears dependent permission grants when view is removed', async () => {
  api.get.mockImplementation(url => url === 'security/permissions/'
    ? Promise.resolve({ data: { restricted: true, grants: [{ user: 3, can_view: true, can_edit: true, can_preview: true, can_download: true }] } })
    : Promise.resolve(listing([])))
  api.post.mockResolvedValue({ data: { updated: true } })
  const { wrapper } = await render('permissions')
  wrapper.findComponent(AssetPicker).vm.$emit('update:modelValue', [{ id: 11 }])
  await flushPromises()
  await button(wrapper, 'تحميل الصلاحيات الحالية').trigger('click')
  await flushPromises()
  await wrapper.get('input[role=switch]').setValue(false)
  await button(wrapper, 'حفظ الصلاحيات المعروضة').trigger('click')
  await flushPromises()
  expect(api.post).toHaveBeenCalledWith('security/permissions/', { resource: 'assets.asset', object_id: 11, restricted: true,
    grants: [{ user: 3, can_view: false, can_edit: false, can_preview: false, can_download: false }] })
})

it('creates an account from only username, password, role and display name', async () => {
  const { wrapper } = await render('users')
  await button(wrapper, 'إضافة مستخدم').trigger('click')
  const form = wrapper.get('form')
  const fields = form.findAll('input, select')
  expect(fields).toHaveLength(4)
  expect(form.text()).toContain('الاسم المعروض')
  await fields[0].setValue('new-editor')
  await fields[1].setValue('test-passphrase-45')
  await fields[2].setValue('   ')
  await fields[3].setValue('editor')
  await form.trigger('submit')
  expect(api.post).not.toHaveBeenCalled()
  expect(wrapper.get('[role="alert"]').text()).toContain('أدخل الاسم المعروض')
  await fields[2].setValue('  أحمد محمد  ')
  api.post.mockResolvedValue({ data: { id: 2 } })
  await form.trigger('submit')
  await flushPromises()
  expect(api.post).toHaveBeenCalledWith('users/', {
    username: 'new-editor', password: 'test-passphrase-45', role: 'editor', first_name: 'أحمد محمد',
  })
  expect(wrapper.find('form').exists()).toBe(false)
})

it('retains the users route and the existing fields when editing an account', async () => {
  api.get.mockResolvedValue(listing([{ id: 2, username: 'editor', role: 'editor', is_active: true }]))
  const { wrapper } = await render('users')
  expect(wrapper.get('nav[aria-label="أقسام الإدارة"]').exists()).toBe(true)
  expect(wrapper.text()).toContain('editor')
  await wrapper.findAll('tbody button').find(control => control.text().startsWith('تعديل')).trigger('click')
  expect(wrapper.find('input[type=email]').exists()).toBe(true)
  expect(wrapper.find('input[type=checkbox]').exists()).toBe(true)
  expect(wrapper.find('input[type=password]').exists()).toBe(false)
  expect(wrapper.findAll('option')).toHaveLength(3)
})
