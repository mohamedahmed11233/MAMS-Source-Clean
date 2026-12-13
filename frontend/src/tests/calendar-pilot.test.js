import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import CalendarView from '../views/CalendarView.vue'
import LibraryLookup from '../components/LibraryLookup.vue'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, setCsrfToken: vi.fn() }))
const page = (results = [], extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
const event = (id, extra = {}) => ({ id, kind: 'occurrence', at: '2026-12-02T10:00:00+02:00', title: 'مجلدًا فعليًا', project: 2, occurrence: 4, state: 'planned', ...extra })
let pinia, wrappers
beforeEach(() => {
  vi.resetAllMocks(); vi.useFakeTimers({ toFake: ['Date'] }); vi.setSystemTime(new Date('2026-12-02T10:00:00Z'))
  wrappers = []; pinia = createPinia(); setActivePinia(pinia); useAuthStore().user = { role: 'administrator' }
  api.get.mockResolvedValue(page()); api.post.mockResolvedValue({ data: { id: 7 } }); api.patch.mockResolvedValue({ data: { id: 7 } })
})
afterEach(() => { wrappers.forEach(wrapper => wrapper.unmount()); vi.useRealTimers() })
const button = (wrapper, text) => wrapper.findAll('button').find(item => item.text().trim() === text)
async function render() {
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/calendar', component: CalendarView }, { path: '/projects/:id/workflow', component: { template: '<div />' } }] })
  await router.push('/calendar'); await router.isReady()
  const wrapper = mount(CalendarView, { attachTo: document.body, global: { plugins: [pinia, router] } }); wrappers.push(wrapper); await flushPromises(); return wrapper
}
async function month(wrapper, value) { await wrapper.get('input[type=month]').setValue(value); await flushPromises() }
const number = value => value.toLocaleString('ar-EG')

describe('Calendar pilot month presentation', () => {
  it('renders the supplied RTL composition with real Cairo today and four legend kinds', async () => {
    const wrapper = await render()
    expect(wrapper.get('section').attributes('dir')).toBe('rtl')
    expect(wrapper.get('h1').text()).toBe('التقويم')
    expect(wrapper.get('.calendar-timezone').text()).toBe('التوقيت: طابا')
    expect(wrapper.findAll('.calendar-legend li')).toHaveLength(4)
    expect(wrapper.findAll('.calendar-weekdays > div').map(item => item.text())).toEqual(['الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت', 'الأحد'])
    expect(wrapper.get('time[aria-current=date]').attributes('datetime')).toBe('2026-12-02')
    expect(wrapper.get('.calendar-schedules').element.open).toBe(false)
  })
  it('uses Monday-first adjacent dates without inventing neighboring-month events', async () => {
    const wrapper = await render(); await month(wrapper, '2026-10')
    const cells = wrapper.findAll('.calendar-day'); expect(cells).toHaveLength(35)
    expect(cells[0].attributes('aria-label')).toBe('2026-09-28')
    expect(cells[34].attributes('aria-label')).toBe('2026-11-01')
    expect(wrapper.findAll('.calendar-day:not(.is-outside)')).toHaveLength(31)
    expect(wrapper.find('.calendar-day.is-outside a').exists()).toBe(false)
    expect(wrapper.find('time[aria-current=date]').exists()).toBe(false)
  })
  it('handles leap February and six-row months', async () => {
    const wrapper = await render(); await month(wrapper, '2024-02')
    expect(wrapper.findAll('.calendar-day:not(.is-outside)')).toHaveLength(29)
    expect(api.get).toHaveBeenLastCalledWith('calendar/', { params: { start: '2024-02-01', end: '2024-02-29', page: 1, page_size: 100 } })
    await month(wrapper, '2021-05'); expect(wrapper.findAll('.calendar-day')).toHaveLength(42)
  })
  it('navigates across years and resets result pagination on month changes', async () => {
    api.get.mockResolvedValue(page([event('one')], { count: 101, next: 'page2' })); const wrapper = await render()
    await button(wrapper, 'التالي').trigger('click'); await flushPromises()
    expect(api.get.mock.calls.at(-1)[1].params.page).toBe(2)
    await wrapper.get('button[aria-label="الشهر القادم"]').trigger('click'); await flushPromises()
    expect(wrapper.get('input[type=month]').element.value).toBe('2027-01')
    expect(api.get).toHaveBeenLastCalledWith('calendar/', { params: { start: '2027-01-01', end: '2027-01-31', page: 1, page_size: 100 } })
    await wrapper.get('button[aria-label="الشهر السابق"]').trigger('click'); await flushPromises()
    expect(wrapper.get('input[type=month]').element.value).toBe('2026-12')
  })
  it('respects API date bounds and rejects an empty month without an invalid request', async () => {
    const wrapper = await render(); await month(wrapper, '1900-01')
    expect(wrapper.get('button[aria-label="الشهر السابق"]').element.disabled).toBe(true)
    await month(wrapper, '9998-12'); expect(wrapper.get('button[aria-label="الشهر القادم"]').element.disabled).toBe(true)
    const calls = api.get.mock.calls.length; await month(wrapper, '')
    expect(api.get.mock.calls).toHaveLength(calls); expect(wrapper.get('[role=alert]').text()).toContain('اختر شهرًا صحيحًا')
    expect(wrapper.find('.calendar-pagination').exists()).toBe(false)
  })
  it('renders all event kinds from actual timestamps, with protected project/occurrence links', async () => {
    api.get.mockResolvedValue(page([event('one'), event('two', { kind: 'scheduled', occurrence: null }), event('three', { kind: 'occurrence_deadline' }), event('four', { kind: 'project_deadline', occurrence: null })]))
    const wrapper = await render()
    expect(wrapper.findAll('a.calendar-event')).toHaveLength(4)
    expect(wrapper.findAll('.calendar-event.calendar-kind-scheduled')).toHaveLength(1)
    expect(wrapper.findAll('.calendar-event .calendar-flag')).toHaveLength(2)
    expect(wrapper.get('.calendar-event time').text()).toBe('10:00')
    expect(wrapper.find('a[href="/projects/2/workflow?occurrence=4"]').exists()).toBe(true)
    expect(wrapper.find('a[href="/projects/2/workflow"]').exists()).toBe(true)
  })
  it('places UTC timestamps on their Cairo calendar day', async () => {
    api.get.mockResolvedValue(page([event('one', { at: '2026-12-01T22:30:00Z' })])); const wrapper = await render()
    const cell = wrapper.get('.calendar-day[aria-label="2026-12-02"]')
    expect(cell.get('a.calendar-event time').text()).toBe('00:30')
    expect(wrapper.get('.calendar-day[aria-label="2026-12-01"]').find('a').exists()).toBe(false)
  })
  it('keeps skipped states and long filenames readable through full accessible labels', async () => {
    api.get.mockResolvedValue(page([event('one', { state: 'skipped', title: 'عنوان طويل <script> لا ينفذ' })])); const wrapper = await render()
    const link = wrapper.get('a.calendar-event'); expect(link.classes()).toContain('is-skipped')
    expect(link.attributes('title')).toContain('تم تخطي المجلد'); expect(link.attributes('aria-label')).toContain('عنوان طويل <script>')
    expect(wrapper.find('script').exists()).toBe(false)
  })
  it('reports current-page coverage instead of implying the entire month is displayed', async () => {
    api.get.mockResolvedValue(page([event('one')], { count: 137, next: 'page2' })); const wrapper = await render()
    const footer = wrapper.get('.calendar-pagination').text()
    expect(footer).toContain(`يعرض هذا العرض ${number(1)} حدث من ${number(137)}`)
    expect(footer).toContain(`الصفحة ${number(1)} من ${number(2)}`)
    expect(footer).toContain('صفحة النتائج الحالية')
    expect(button(wrapper, 'السابق').element.disabled).toBe(true)
  })
  it('has a real empty month with no sample events or false counts', async () => {
    const wrapper = await render(); expect(wrapper.text()).toContain('لا توجد مواعيد في الشهر المحدد')
    expect(wrapper.find('a.calendar-event').exists()).toBe(false)
    expect(wrapper.get('.calendar-pagination').text()).toContain(`يعرض هذا العرض ${number(0)} حدث من ${number(0)}`)
  })
  it('shows loading/error/retry without stale grid data', async () => {
    let finish; api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const wrapper = await render(); expect(wrapper.get('[role=status]').text()).toContain('جارٍ تحميل التقويم')
    expect(wrapper.find('.calendar-grid').exists()).toBe(false); finish(page()); await flushPromises()
    api.get.mockRejectedValueOnce(new Error('offline')); await month(wrapper, '2027-01')
    expect(wrapper.get('[role=alert]').text()).toContain('تعذر الاتصال'); expect(wrapper.find('.calendar-pagination').exists()).toBe(false)
    await button(wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises(); expect(wrapper.find('.calendar-grid').exists()).toBe(true)
  })
  it('ignores a late response from the previous month', async () => {
    let finish; api.get.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const wrapper = await render(); await month(wrapper, '2027-01')
    finish(page([event('old')], { count: 100 })); await flushPromises()
    expect(wrapper.find('a.calendar-event').exists()).toBe(false)
    expect(wrapper.get('.calendar-pagination').text()).toContain(`من ${number(0)}`)
  })
})

describe('Calendar schedule integration', () => {
  const schedule = { id: 7, project: 2, project_name: 'مشروع متكرر', frequency: 'monthly', interval: 2, start_date: '2026-12-01', end_date: null, day_of_week: null, day_of_month: 15, starts_time: '11:30:00', timezone: 'Africa/Cairo', reminder_hours: 12, enabled: true }
  async function choose(wrapper) {
    api.get.mockImplementation(url => Promise.resolve(url === 'schedules/' ? page([schedule]) : page()))
    await button(wrapper, 'تحميل الجداول').trigger('click'); await flushPromises()
    await wrapper.findAll('button').find(item => item.text().includes('مشروع متكرر ·')).trigger('click'); await flushPromises()
  }
  it('keeps Viewer read-only and does not load schedule administration', async () => {
    useAuthStore().user = { role: 'viewer' }; const wrapper = await render()
    expect(wrapper.find('form').exists()).toBe(false); expect(wrapper.find('.calendar-schedules').exists()).toBe(false)
    expect(api.get.mock.calls.every(([url]) => url === 'calendar/')).toBe(true)
  })
  it('shows the three compact recurrence options with native radio semantics', async () => {
    const wrapper = await render()
    expect(wrapper.get('[role=radiogroup]').attributes('aria-labelledby')).toBe('calendar-frequency-label')
    expect(wrapper.findAll('input[name=schedule-frequency]').map(item => item.element.value)).toEqual(['weekly', 'monthly', 'custom'])
    expect(wrapper.get('input[name=schedule-frequency]:checked').element.value).toBe('weekly')
    expect(wrapper.findAll('.calendar-schedule-row')).toHaveLength(3)
  })
  it.each(['monthly', 'custom'])('submits the %s option with the existing API field contract', async frequency => {
    const wrapper = await render()
    wrapper.findComponent(LibraryLookup).vm.$emit('update:modelValue', '2')
    await wrapper.get(`input[name=schedule-frequency][value=${frequency}]`).setValue(true)
    await wrapper.get('input[aria-label="فاصل التكرار"]').setValue('2')
    await wrapper.get('form input[type=date]').setValue('2026-12-03')
    if (frequency === 'monthly') await wrapper.get('input[type=number][max="31"]').setValue('15')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('schedules/', expect.objectContaining({ project: 2, frequency, interval: 2, day_of_week: null, day_of_month: frequency === 'monthly' ? 15 : null }))
  })
  it('uses the accessible enabled switch and preserves an explicit disabled schedule', async () => {
    const wrapper = await render()
    wrapper.findComponent(LibraryLookup).vm.$emit('update:modelValue', '2')
    await wrapper.get('form input[type=date]').setValue('2026-12-03')
    const toggle = wrapper.get('input[role=switch]'); expect(toggle.element.checked).toBe(true)
    await toggle.setValue(false); await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('schedules/', expect.objectContaining({ enabled: false }))
  })
  it('keeps Viewer event navigation and month browsing without administrative calls', async () => {
    useAuthStore().user = { role: 'viewer' }; api.get.mockResolvedValue(page([event('one')]))
    const wrapper = await render()
    expect(wrapper.get('.calendar-view').classes()).toContain('is-viewer')
    expect(wrapper.get('a.calendar-event').attributes('href')).toBe('/projects/2/workflow?occurrence=4')
    await wrapper.get('button[aria-label="الشهر القادم"]').trigger('click'); await flushPromises()
    expect(wrapper.get('input[type=month]').element.value).toBe('2027-01')
    expect(wrapper.find('.calendar-schedules').exists()).toBe(false)
    expect(api.get.mock.calls.every(([url]) => url === 'calendar/')).toBe(true)
    expect(api.post).not.toHaveBeenCalled(); expect(api.patch).not.toHaveBeenCalled()
  })
  it('removes the schedule form immediately when edit permission is lost', async () => {
    const wrapper = await render(), form = wrapper.get('form')
    useAuthStore().user = { role: 'viewer' }; await flushPromises()
    expect(wrapper.find('form').exists()).toBe(false)
    await form.trigger('submit'); await flushPromises()
    expect(api.post).not.toHaveBeenCalled(); expect(api.patch).not.toHaveBeenCalled()
  })
  it('updates an existing monthly schedule without converting it into a new schedule', async () => {
    const wrapper = await render(); await choose(wrapper)
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.patch).toHaveBeenCalledWith('schedules/7/', expect.objectContaining({ project: 2, frequency: 'monthly', interval: 2, day_of_month: 15, day_of_week: null, starts_time: '11:30', end_date: null }))
    expect(api.post).not.toHaveBeenCalled(); expect(wrapper.text()).toContain('تم حفظ الجدول')
  })
  it('generates the selected month explicitly and refreshes the actual calendar', async () => {
    const wrapper = await render(); await choose(wrapper); api.post.mockResolvedValue({ data: { created_or_adopted: [4, 5] } })
    await button(wrapper, 'توليد مجلدات الشهر المعروض').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('schedules/7/generate/', { start: '2026-12-01', end: '2026-12-31' })
    expect(wrapper.text()).toContain('تم توليد أو ربط 2 مجلد')
  })
  it('resets the complete form when preparing another schedule', async () => {
    const wrapper = await render(); await choose(wrapper); await button(wrapper, 'إعداد جدول آخر').trigger('click')
    expect(wrapper.findComponent(LibraryLookup).props('modelValue')).toBe('')
    expect(wrapper.get('input[name="schedule-frequency"]:checked').element.value).toBe('weekly')
    expect(button(wrapper, 'توليد مجلدات الشهر المعروض').element.disabled).toBe(true)
  })
  it('keeps a schedule failure separate from successful calendar data', async () => {
    const wrapper = await render(); api.get.mockRejectedValueOnce(new Error('offline'))
    await button(wrapper, 'تحميل الجداول').trigger('click'); await flushPromises()
    expect(wrapper.get('.calendar-schedules [role=alert]').text()).toContain('تعذر الاتصال')
    expect(wrapper.find('.calendar-grid').exists()).toBe(true)
  })
  it('blocks duplicate writes and does not refresh after unmount', async () => {
    let finish; const wrapper = await render()
    wrapper.findComponent(LibraryLookup).vm.$emit('update:modelValue', '2'); await flushPromises()
    api.post.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    await wrapper.get('form').trigger('submit'); await wrapper.get('form').trigger('submit')
    expect(api.post).toHaveBeenCalledTimes(1)
    expect(wrapper.get('fieldset').element.disabled).toBe(true)
    wrapper.unmount(); const calls = api.get.mock.calls.length; finish({ data: { id: 7 } }); await flushPromises()
    expect(api.get.mock.calls).toHaveLength(calls)
  })
})
