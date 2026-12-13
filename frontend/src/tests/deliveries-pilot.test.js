import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { authGuard, routes } from '../router'
import DeliveriesView from '../views/DeliveriesView.vue'
import DeliveryDetailView from '../views/DeliveryDetailView.vue'
import ProjectWorkflowView from '../views/ProjectWorkflowView.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn() }, setCsrfToken: vi.fn() }))

const item = {
  id: 5, project: 2, occurrence: 3, version: 8, version_number: 4, recipient: 'إدارة الإنتاج',
  kind: 'internal_presentation', status: 'delivered', created_at: '2026-11-25T10:00:00Z', delivered_at: '2026-11-28T12:00:00Z',
}
const project = { id: 2, name: 'المشروع الفعلي', project_type: 'recurring_occasion' }
const occurrence = { id: 3, title: 'المجلد الفعلية', starts_at: '2026-11-25T10:00:00Z' }
const version = { id: 8, number: 4, output_asset: 19, approval_status: 'approved' }
const asset = { id: 19, original_filename: 'output.mp4', thumbnail_url: '/api/assets/19/thumbnail/' }
const page = (results = [], extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
const records = { 'projects/2/': project, 'occurrences/3/': occurrence, 'versions/8/': version, 'assets/19/': asset }
let pinia, wrappers

function load(url) {
  if (url in records) return Promise.resolve({ data: records[url] })
  if (url === 'deliveries/') return Promise.resolve(page([item]))
  if (url === 'projects/') return Promise.resolve(page([project]))
  if (url === 'occurrences/') return Promise.resolve(page([occurrence]))
  if (url === 'versions/') return Promise.resolve(page([version]))
  if (url === 'projects/2/workflow/') return Promise.resolve({ data: { latest_approved_version: version } })
  return Promise.resolve(page())
}

beforeEach(() => {
  vi.resetAllMocks()
  wrappers = []
  pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = { id: 1, role: 'administrator' }
  useAuthStore().hydrated = true
  api.get.mockImplementation(load)
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))

async function render(path = '/deliveries', component = DeliveriesView) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(component, { attachTo: document.body, global: { plugins: [pinia, router] } })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

const button = (wrapper, label) => wrapper.findAll('button').find(item => item.text().trim() === label)

it('shows the actual delivery fields and authorized asset, resolving duplicate references once', async () => {
  api.get.mockImplementation(url => url === 'deliveries/' ? Promise.resolve(page([item, { ...item, id: 6, status: 'pending', delivered_at: null }])) : load(url))
  const { wrapper } = await render()
  expect(wrapper.findAll('thead th')).toHaveLength(8)
  const [completed, pending] = wrapper.findAll('tbody tr')
  expect(completed.text()).toContain('تم التسليم')
  expect(completed.text()).toContain(project.name)
  expect(completed.text()).toContain(occurrence.title)
  expect(completed.get('img').attributes('src')).toBe(asset.thumbnail_url)
  expect(completed.get('.deliveries-preview').attributes('href')).toBe('/assets/19')
  expect(completed.get('.deliveries-recipient').attributes('href')).toBe('/deliveries/5')
  expect(completed.get('.deliveries-project').attributes('href')).toContain('tab=delivery&occurrence=3')
  expect(pending.text()).toContain('قيد الانتظار')
  expect(pending.findAll('time')).toHaveLength(1)
  for (const url of Object.keys(records)) expect(api.get.mock.calls.filter(([path]) => path === url)).toHaveLength(1)
})

it('keeps the delivery visible if the asset is restricted, without a thumbnail or asset link', async () => {
  api.get.mockImplementation(url => url === 'assets/19/' ? Promise.reject({ response: { status: 404 } }) : load(url))
  const { wrapper } = await render()
  expect(wrapper.get('tbody').text()).toContain(item.recipient)
  expect(wrapper.find('tbody img').exists()).toBe(false)
  expect(wrapper.find('a[href="/assets/19"]').exists()).toBe(false)
})

it('resets narrower filters and the page when a different project is selected', async () => {
  const { wrapper, router } = await render('/deliveries?project=7&occurrence=3&version=8&page=2')
  await wrapper.get('button[aria-label="المشروع"]').trigger('click')
  await flushPromises()
  await button(wrapper, project.name).trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.query).toEqual({ project: '2' })
  expect(api.get).toHaveBeenCalledWith('deliveries/', { params: { project: '2', page: 1 } })
  await wrapper.get('button[aria-label="المجلد"]').trigger('click')
  await flushPromises()
  expect(api.get).toHaveBeenCalledWith('occurrences/', { params: { project: '2', page: 1 } })
  await button(wrapper, occurrence.title).trigger('click')
  await flushPromises()
  await wrapper.get('button[aria-label="النسخة"]').trigger('click')
  await flushPromises()
  expect(api.get).toHaveBeenCalledWith('versions/', { params: { project: '2', occurrence: '3', page: 1 } })
})

it('uses the backend total and page boundaries while keeping the selected filters', async () => {
  api.get.mockImplementation((url, options) => url === 'deliveries/' && options.params.page === '2'
    ? Promise.resolve(page([item], { count: 51, previous: 'page1' }))
    : load(url))
  const { wrapper, router } = await render('/deliveries?project=2&page=2')
  expect(wrapper.get('.deliveries-count').text()).toBe('٥١ تسليم')
  expect(wrapper.get('.deliveries-pagination').text()).toContain('عرض ٥١–٥١ من ٥١')
  expect(button(wrapper, 'التالي').element.disabled).toBe(true)
  await button(wrapper, 'السابق').trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.query).toEqual({ project: '2', page: '1' })
})

it('links the create action to the existing delivery form and preserves it when selecting an occurrence', async () => {
  const { wrapper, router } = await render()
  await wrapper.get('.deliveries-heading button').trigger('click')
  await wrapper.get('button[aria-label="مشروع التسليم"]').trigger('click')
  await flushPromises()
  await button(wrapper, project.name).trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.fullPath).toBe('/projects/2/workflow?tab=delivery')
  const workflow = await render(router.currentRoute.value.fullPath, ProjectWorkflowView)
  await workflow.wrapper.get('.project-folder-table tbody a').trigger('click')
  await flushPromises()
  expect(workflow.router.currentRoute.value.query).toEqual({ occurrence: '3', tab: 'delivery' })
  expect(workflow.wrapper.get('form[aria-label="تسجيل تسليم"]').findAll('option').some(option => option.text() === 'النسخة 4')).toBe(true)
})

it('allows Viewer reads and gates signed-out access', async () => {
  useAuthStore().user = { id: 2, role: 'viewer' }
  const { wrapper, router } = await render()
  expect(wrapper.find('.deliveries-heading button').exists()).toBe(false)
  expect(wrapper.get('tbody').text()).toContain(item.recipient)
  useAuthStore().user = null
  expect(await authGuard(router.currentRoute.value)).toEqual({ name: 'login', query: { redirect: '/deliveries' } })
})

it('retries a failed load without inventing counts or rows', async () => {
  api.get.mockRejectedValueOnce(new Error('offline'))
  api.get.mockResolvedValueOnce(page())
  const { wrapper } = await render()
  expect(wrapper.get('[role=alert]').text()).toContain('تعذر تحميل التسليمات')
  expect(wrapper.find('.deliveries-count').exists()).toBe(false)
  await button(wrapper, 'إعادة المحاولة').trigger('click')
  await flushPromises()
  expect(wrapper.get('tbody').text()).toContain('لا توجد تسليمات مسجلة')
  expect(wrapper.get('.deliveries-count').text()).toBe('٠ تسليم')
})

const pendingDelivery = { ...item, status: 'pending', delivered_at: null, approval: 1, created_by: 4, workflow_revision: 3, notes: 'ملاحظات التسليم' }
const outputMedia = { ...asset, media_type: 'video', preview_url: '/api/assets/19/preview/', download_url: '/api/assets/19/download/', is_sensitive: true, size_bytes: 1024, width: 1920, height: 1080 }
const created = { id: 10, action: 'delivery_created', actor_username: 'production-editor', details: { delivery: 5 }, created_at: item.created_at }

function detailData(url) {
  if (url === 'deliveries/5/') return Promise.resolve({ data: pendingDelivery })
  if (url === 'assets/19/') return Promise.resolve({ data: outputMedia })
  if (url === 'workflow-activities/') return Promise.resolve(page([created]))
  return load(url)
}

it('shows the selected record, protected output and scoped history in the RTL details flow', async () => {
  api.get.mockImplementation(detailData)
  const { wrapper, router } = await render('/deliveries/5?project=2&page=2', DeliveryDetailView)
  expect(router.currentRoute.value.name).toBe('delivery-detail')
  expect(wrapper.get('h1').text()).toContain(item.recipient)
  expect(wrapper.get('.delivery-detail-sensitive').text()).toBe('حساس')
  expect(wrapper.get('.delivery-detail-info').text()).toContain(project.name)
  expect(wrapper.get('.delivery-detail-info').text()).toContain(occurrence.title)
  expect(wrapper.get('.delivery-detail-info').text()).toContain(pendingDelivery.notes)
  expect(wrapper.get('.delivery-detail-info').text()).toContain(created.actor_username)
  expect(wrapper.get('video').attributes('src')).toBe(outputMedia.preview_url)
  expect(wrapper.get('video').attributes('poster')).toBe(outputMedia.thumbnail_url)
  expect(wrapper.get(`a[href="${outputMedia.download_url}"]`).text()).toBe('تنزيل')
  expect(wrapper.get('.delivery-detail-breadcrumb a').attributes('href')).toBe('/deliveries?project=2&page=2')
  expect(api.get).toHaveBeenCalledWith('workflow-activities/', { params: { version: 8, page: 1 } })
})

it('keeps Viewer access read-only and hides a restricted output', async () => {
  useAuthStore().user = { id: 2, role: 'viewer' }
  api.get.mockImplementation(url => url === 'assets/19/' ? Promise.reject({ response: { status: 404 } }) : detailData(url))
  const { wrapper, router } = await render('/deliveries/5', DeliveryDetailView)
  expect(wrapper.get('.delivery-detail-preview').text()).toBe('ملف النسخة غير متاح.')
  expect(wrapper.find('video, img, a[href="/assets/19"], .delivery-detail-sensitive').exists()).toBe(false)
  expect(button(wrapper, 'إتمام التسليم')).toBeUndefined()
  expect(button(wrapper, 'إلغاء التسليم')).toBeUndefined()
  useAuthStore().user = null
  expect(await authGuard(router.currentRoute.value)).toEqual({ name: 'login', query: { redirect: '/deliveries/5' } })
})

it.each([
  ['إتمام التسليم', 'complete', 'delivered', 'تم التسليم', 'تم إتمام التسليم'],
  ['إلغاء التسليم', 'cancel', 'cancelled', 'ملغى', 'تم إلغاء التسليم'],
])('confirms %s and updates the server status and history', async (label, command, status, badge, eventLabel) => {
  useAuthStore().user = { id: 2, role: 'editor' }
  api.get.mockImplementation(detailData)
  api.post.mockImplementation(() => {
    api.get.mockImplementation(url => url === 'workflow-activities/'
      ? Promise.resolve(page([{ ...created, id: 11, action: `delivery_${status}` }, created]))
      : detailData(url))
    return Promise.resolve({ data: { ...pendingDelivery, status, workflow_revision: 4, delivered_at: status === 'delivered' ? item.delivered_at : null } })
  })
  const { wrapper } = await render('/deliveries/5', DeliveryDetailView)
  await button(wrapper, label).trigger('click')
  expect(api.post).not.toHaveBeenCalled()
  await button(wrapper, 'تأكيد').trigger('click')
  await flushPromises()
  expect(api.post).toHaveBeenCalledOnce()
  expect(api.post).toHaveBeenCalledWith(`deliveries/5/${command}/`, { expected_revision: 3 })
  expect(wrapper.get('.delivery-detail-heading .deliveries-status').text()).toBe(badge)
  expect(wrapper.get('.delivery-detail-history li').text()).toContain(eventLabel)
  expect(wrapper.get('.delivery-detail-info').text().includes('تاريخ التسليم')).toBe(status === 'delivered')
  expect(button(wrapper, 'إتمام التسليم')).toBeUndefined()
})

it('refreshes a stale delivery revision and never repeats the request automatically', async () => {
  api.get.mockImplementation(detailData)
  api.post.mockImplementation(() => {
    api.get.mockImplementation(url => url === 'deliveries/5/'
      ? Promise.resolve({ data: { ...pendingDelivery, status: 'cancelled', workflow_revision: 4 } })
      : detailData(url))
    return Promise.reject({ response: { status: 409 } })
  })
  const { wrapper } = await render('/deliveries/5', DeliveryDetailView)
  await button(wrapper, 'إتمام التسليم').trigger('click')
  await button(wrapper, 'تأكيد').trigger('click')
  await flushPromises()
  expect(api.post).toHaveBeenCalledOnce()
  expect(wrapper.get('[role=alert]').text()).toContain('تم تحديث العرض')
  expect(wrapper.get('.delivery-detail-heading .deliveries-status').text()).toBe('ملغى')
  expect(button(wrapper, 'إتمام التسليم')).toBeUndefined()
})

it('uses a protected thumbnail after preview failure and loads filtered events across pages', async () => {
  api.get.mockImplementation((url, options) => url === 'workflow-activities/'
    ? Promise.resolve(options.params.page === 1
      ? page([{ ...created, details: { delivery: 6 } }], { next: 'page2' })
      : page([created, { ...created, id: 11, action: 'review_recorded' }]))
    : detailData(url))
  const { wrapper } = await render('/deliveries/5', DeliveryDetailView)
  await wrapper.get('video').trigger('error')
  expect(wrapper.get('.delivery-detail-preview img').attributes('src')).toBe(outputMedia.thumbnail_url)
  expect(wrapper.get('.delivery-detail-preview').text()).toContain('تعذر تشغيل المعاينة')
  expect(wrapper.find('.delivery-detail-history li').exists()).toBe(false)
  await button(wrapper, 'تحميل أحداث أقدم').trigger('click')
  await flushPromises()
  expect(wrapper.findAll('.delivery-detail-history li')).toHaveLength(1)
  expect(wrapper.get('.delivery-detail-history li').text()).toContain(created.actor_username)
})

it('allows retrying a failed delivery load independently from its related data', async () => {
  api.get.mockImplementation(detailData).mockRejectedValueOnce({ response: { status: 404 } })
  const { wrapper } = await render('/deliveries/5', DeliveryDetailView)
  expect(wrapper.get('[role=alert]').text()).toBe('التسليم غير متاح.')
  expect(api.get).toHaveBeenCalledTimes(1)
  await button(wrapper, 'إعادة المحاولة').trigger('click')
  await flushPromises()
  expect(wrapper.get('h1').text()).toContain(item.recipient)
})
