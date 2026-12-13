import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes } from '../router'
import { dashboardDefaults } from '../services/dashboard'
import DashboardView from '../views/DashboardView.vue'
import DashboardImagePicker from '../components/DashboardImagePicker.vue'
import LibraryLookup from '../components/LibraryLookup.vue'
import AssetPicker from '../components/AssetPicker.vue'

vi.mock('../services/api', async original => ({ ...await original(), api: { get: vi.fn(), put: vi.fn() } }))
let pinia, layout, wrappers
const project = { id: 12, name: 'مشروع قائم', status: 'active', production_status: 'editing', updated_at: '2026-12-02T10:00:00Z' }
beforeEach(() => {
  vi.resetAllMocks()
  pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = { id: 1, username: 'admin', role: 'administrator' }
  useAuthStore().hydrated = true
  layout = { revision: 3, settings: JSON.parse(JSON.stringify(dashboardDefaults)), projects: [], images: [] }
  wrappers = []
  api.get.mockImplementation(url => Promise.resolve({ data: url === 'admin/login-media/' ? {items:[],formats:['.png'],max_bytes:1000,max_files:12} : url === 'dashboard-layout/' ? layout : { results: url === 'projects/' ? [project] : [] } }))
  api.put.mockImplementation((_, payload) => Promise.resolve({ data: { ...layout, settings: JSON.parse(JSON.stringify(payload.settings)), revision: 4 } }))
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
async function render() {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/dashboard')
  const wrapper = mount(DashboardView, { global: { plugins: [pinia, router] } })
  wrappers.push(wrapper)
  await flushPromises()
  return wrapper
}
const button = (wrapper, label) => wrapper.findAll('button').find(button => button.text() === label)

it('saves editable shortcut text, cover and selected project annotation with the current revision', async () => {
  const wrapper = await render()
  await button(wrapper, 'تخصيص الداشبورد').trigger('click')
  const editor = wrapper.get('.dashboard-editor')
  await editor.findAll('label').find(label => label.text() === 'عنوان الوصول السريع').get('input').setValue('وصول القسم')
  const first = editor.get('.dashboard-editor-item')
  await first.get('input').setValue('مكتبة القسم')
  await first.get('textarea').setValue('وصف خاص')
  wrapper.findAllComponents(DashboardImagePicker)[0].vm.$emit('update:modelValue', 91)
  await editor.findAll('label').find(label => label.text().startsWith('طريقة العرض')).get('select').setValue('selected')
  wrapper.findComponent(LibraryLookup).vm.$emit('selected', project)
  await flushPromises()
  await editor.findAll('label').find(label => label.text() === 'تعليق الداشبورد').get('textarea').setValue('تجهيز العرض')
  await editor.get('form').trigger('submit')
  await flushPromises()
  const [url, payload] = api.put.mock.calls[0]
  expect(url).toBe('dashboard-layout/')
  expect(payload.expected_revision).toBe(3)
  expect(payload.settings.shortcuts[0]).toEqual({ to: '/library', title: 'مكتبة القسم', subtitle: 'وصف خاص', image_asset: 91 })
  expect(payload.settings.projects).toEqual([{ project: 12, note: 'تجهيز العرض', image_asset: null }])
  expect(wrapper.find('.dashboard-editor').exists()).toBe(false)
  expect(wrapper.get('#quick-heading').text()).toContain('وصول القسم')
})

it.each(['viewer', 'editor'])('shows saved project annotations and a neutral type icon without edit controls for %s', async role => {
  useAuthStore().user.role = role
  layout.settings.project_mode = 'selected'
  layout.settings.projects = [{ project: 12, note: 'تعليق البطاقة', image_asset: 91 }]
  layout.projects = [project]
  layout.images = [{ id: 91, url: '/api/assets/91/thumbnail/', original_filename: 'cover.jpg' }]
  const wrapper = await render()
  expect(button(wrapper, 'تخصيص الداشبورد')).toBeUndefined()
  expect(wrapper.get('.mams-project-note').text()).toBe('تعليق البطاقة')
  expect(wrapper.find('.mams-project-art img').exists()).toBe(false)
  expect(wrapper.get('.mams-project-art .mams-icon').exists()).toBe(true)
  expect(api.put).not.toHaveBeenCalled()
})

it('preserves the draft on a revision conflict and requires reload before saving again', async () => {
  api.put.mockRejectedValue({ response: { status: 409 } })
  const wrapper = await render()
  await button(wrapper, 'تخصيص الداشبورد').trigger('click')
  await wrapper.get('.dashboard-editor form input').setValue('ترحيب جديد')
  await wrapper.get('.dashboard-editor form').trigger('submit')
  await flushPromises()
  expect(wrapper.get('.dashboard-editor [role=alert]').text()).toContain('مدير آخر')
  expect(wrapper.get('.dashboard-editor form input').element.value).toBe('ترحيب جديد')
  expect(button(wrapper, 'حفظ التخصيص').element.disabled).toBe(true)
  expect(api.put).toHaveBeenCalledOnce()
})

it('cancels local edits and leaves the saved configuration unchanged', async () => {
  const wrapper = await render()
  await button(wrapper, 'تخصيص الداشبورد').trigger('click')
  await wrapper.get('.dashboard-editor form input').setValue('تعديل محلي')
  await button(wrapper, 'إلغاء').trigger('click')
  await flushPromises()
  expect(api.put).not.toHaveBeenCalled()
  expect(wrapper.get('h1').text()).toContain('مرحبًا،')
})

it('does not submit the customization form when an embedded upload button is clicked', async () => {
  const form = document.createElement('form')
  document.body.append(form)
  const submit = vi.fn(event => event.preventDefault())
  form.addEventListener('submit', submit)
  const wrapper = mount(DashboardImagePicker, { attachTo: form, props: { modelValue: null, images: [] },
    global: { stubs: { MediaUpload: { template: '<button>رفع صورة تجريبية</button>' } } } })
  wrappers.push(wrapper)
  wrapper.findAll('button').find(button => button.text() === 'رفع صورة تجريبية').element.click()
  expect(submit).not.toHaveBeenCalled()
  wrapper.findComponent(AssetPicker).vm.$emit('update:modelValue', [{ id: 21, original_filename: 'cover.jpg' }])
  await wrapper.setProps({ modelValue: 21 })
  expect(wrapper.text()).toContain('cover.jpg')
  wrapper.unmount()
  form.remove()
})
