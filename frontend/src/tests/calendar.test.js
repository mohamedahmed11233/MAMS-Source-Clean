import { beforeEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes, authGuard } from '../router'
import CalendarView from '../views/CalendarView.vue'
import NotificationsView from '../views/NotificationsView.vue'
import OccurrenceReferences from '../components/OccurrenceReferences.vue'
import LibraryLookup from '../components/LibraryLookup.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, setCsrfToken: vi.fn() }))
let pinia
const page = (results = [], next = null) => ({ data: { results, count: results.length, next, previous: null } })
beforeEach(() => { vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); useAuthStore().user = { role: 'editor' }; useAuthStore().hydrated = true; api.get.mockResolvedValue(page()) })
async function render(component, props = {}) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/calendar')
  const wrapper = mount(component, { props, global: { plugins: [pinia, router] } })
  await flushPromises()
  return wrapper
}

it('loads the selected month and renders real scheduled and deadline events', async () => {
  api.get.mockResolvedValue(page([{ id:'s1', kind:'scheduled', at:'2026-11-06T10:00:00+02:00', title:'الجمعة', project:1, occurrence:null }, { id:'o1', kind:'occurrence_deadline', at:'2026-11-06T11:00:00+02:00', title:'زيارة', project:1, occurrence:4 }]))
  const wrapper = await render(CalendarView)
  await wrapper.get('input[type="month"]').setValue('2026-11'); await flushPromises()
  expect(api.get).toHaveBeenLastCalledWith('calendar/', { params:{ start:'2026-11-01', end:'2026-11-30', page:1, page_size:100 } })
  expect(wrapper.text()).toContain('موعد متكرر مخطط'); expect(wrapper.text()).toContain('موعد نهائي للمجلد')
  expect(wrapper.find('a[href="/projects/1/workflow?occurrence=4"]').exists()).toBe(true)
  wrapper.unmount()
})
it('hides schedule writes from viewers and reports an empty calendar', async () => {
  useAuthStore().user = { role:'viewer' }
  const wrapper = await render(CalendarView)
  expect(wrapper.text()).toContain('لا توجد مواعيد')
  expect(wrapper.find('form').exists()).toBe(false)
  wrapper.unmount()
})
it('submits a weekly schedule with Friday and explicit enabled/reminder/time values', async () => {
  api.post.mockResolvedValue({ data: { id:7 } })
  const wrapper = await render(CalendarView)
  wrapper.findComponent(LibraryLookup).vm.$emit('update:modelValue', '1')
  await wrapper.get('form input[type="date"]').setValue('2026-11-01')
  await wrapper.get('form').trigger('submit'); await flushPromises()
  expect(api.post).toHaveBeenCalledWith('schedules/', expect.objectContaining({ project:1, frequency:'weekly', day_of_week:4, day_of_month:null, enabled:true, reminder_hours:24, starts_time:'10:00' }))
  await wrapper.findAll('button').find(item => item.text() === 'توليد مجلدات الشهر المعروض').trigger('click'); await flushPromises()
  expect(api.post.mock.calls.at(-1)[0]).toBe('schedules/7/generate/')
  wrapper.unmount()
})
it('shows calendar failures without invented events', async () => {
  api.get.mockRejectedValue(new Error('offline'))
  const wrapper = await render(CalendarView)
  expect(wrapper.get('[role="alert"]').text()).toContain('تعذر الاتصال')
  expect(wrapper.find('a[href*="/workflow"]').exists()).toBe(false)
  wrapper.unmount()
})
it('paginates calendar results rather than claiming the first page is complete', async () => {
  api.get.mockResolvedValue(page([], '/api/calendar/?page=2'))
  const wrapper = await render(CalendarView)
  await wrapper.get('nav[aria-label="صفحات التقويم"]').findAll('button')[1].trigger('click'); await flushPromises()
  expect(api.get.mock.calls.at(-1)[1].params.page).toBe(2)
  wrapper.unmount()
})
it('renders scoped notifications and marks only the chosen record read', async () => {
  const item = { id:3, project:1, occurrence:4, project_name:'زيارة', occurrence_title:'الجمعة', kind:'reminder', read_at:null }
  api.get.mockResolvedValue(page([item])); api.post.mockResolvedValue({ data:{ ...item, read_at:'2026-11-26T10:00:00Z' } })
  const wrapper = await render(NotificationsView)
  expect(wrapper.text()).toContain('زيارة')
  await wrapper.findAll('button').find(button => button.text() === 'تعليم كمقروء').trigger('click'); await flushPromises()
  expect(api.post).toHaveBeenCalledWith('notifications/3/read/', {})
  expect(wrapper.text()).toContain('مقروء')
  wrapper.unmount()
})
it('shows notification empty and error states', async () => {
  const wrapper = await render(NotificationsView)
  expect(wrapper.text()).toContain('لا توجد إشعارات')
  api.get.mockRejectedValue(new Error('offline'))
  await wrapper.findAll('button').find(button => button.text() === 'تحديث').trigger('click'); await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('تعذر الاتصال')
  wrapper.unmount()
})
it('carries selected existing references without copying media', async () => {
  api.get.mockImplementation(url => Promise.resolve(url.endsWith('/references/') ? page([{ id:5, original_filename:'intro.mp4', tag_labels:[{ name:'مقدمة' }], category_labels:[] }]) : url === 'capture-links/' ? page() : { data:{ auto_link_capture:false } }))
  api.post.mockResolvedValue({ data:{} })
  const wrapper = await render(OccurrenceReferences, { occurrence:4, canEdit:true })
  expect(wrapper.text()).toContain('مقدمة')
  await wrapper.findAll('input[type="checkbox"]')[0].setValue(true)
  await wrapper.findAll('button').find(button => button.text() === 'ربط المراجع المختارة').trigger('click'); await flushPromises()
  expect(api.post).toHaveBeenCalledWith('occurrences/4/carry/', { asset_ids:[5] })
  wrapper.unmount()
})
it('requires an explicit opt-in for date-based auto linking', async () => {
  api.get.mockImplementation(url => Promise.resolve(url === 'occurrences/4/' ? { data:{ auto_link_capture:false } } : page()))
  api.patch.mockResolvedValue({ data:{} })
  const wrapper = await render(OccurrenceReferences, { occurrence:4, canEdit:true })
  expect(api.patch).not.toHaveBeenCalled()
  await wrapper.get('input[type="checkbox"]').setValue(true); await flushPromises()
  expect(api.patch).toHaveBeenCalledWith('occurrences/4/', { auto_link_capture:true })
  wrapper.unmount()
})
it('guards calendar and notification routes with authentication', async () => {
  useAuthStore().user = null
  for (const name of ['calendar','notifications']) {
    const route = routes.find(item => item.name === name)
    expect(await authGuard({ meta:route.meta, fullPath:route.path })).toMatchObject({ name:'login' })
  }
})
