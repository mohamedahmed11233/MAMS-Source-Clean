import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { useWorkflowStore } from '../stores/workflow'
import { routes, authGuard } from '../router'
import ProjectWorkflowView from '../views/ProjectWorkflowView.vue'
import WorkflowsView from '../views/WorkflowsView.vue'
import VersionComparison from '../components/VersionComparison.vue'
import VersionReviewPanel from '../components/VersionReviewPanel.vue'
import AssetPicker from '../components/AssetPicker.vue'
import MediaUpload from '../components/MediaUpload.vue'

vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn() }, setCsrfToken: vi.fn() }))
let pinia
const page = results => ({ data: { results, count: results.length, next: null, previous: null } })
const project = { id: 1, name: 'مشروع تجريبي', project_type: 'ongoing', production_status: 'planned' }
const draft = { id: 10, number: 1, project: 1, approval_status: 'pending', submitted_at: null, workflow_revision: 0, changelog: 'تحديث أول', output_asset: 5, created_at: '2026-11-27T10:00:00Z' }
const approved = { ...draft, id: 11, number: 2, approval_status: 'approved', submitted_at: '2026-11-27T11:00:00Z', workflow_revision: 2 }
function setupResponses({ recurring = false, versions = [draft, approved], summary = {} } = {}) {
  api.get.mockImplementation(url => {
    if (url === 'projects/1/') return Promise.resolve({ data: { ...project, ...(recurring ? { project_type: 'recurring_occasion' } : {}) } })
    if (url === 'occurrences/') return Promise.resolve(page(recurring ? [{ id: 20, title: 'زيارة', starts_at: '2026-11-27T10:00:00Z' }] : []))
    if (url === 'projects/1/workflow/') return Promise.resolve({ data: { project: 1, occurrence: recurring ? 20 : null, production_status: 'planned', latest_uploaded_version: approved, latest_approved_version: approved, presented_version: draft, ...summary } })
    if (url === 'versions/') return Promise.resolve(page(versions))
    if (url === 'deliveries/') return Promise.resolve(page([]))
    if (url === 'workflow-activities/') return Promise.resolve(page([]))
    if (url === 'projects/') return Promise.resolve(page([project]))
    return Promise.resolve(page([]))
  })
}
beforeEach(() => { vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia); useAuthStore().user = { role: 'administrator' }; useAuthStore().hydrated = true; setupResponses() })
async function render(path = '/projects/1/workflow', component = ProjectWorkflowView) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path); await router.isReady()
  const wrapper = mount(component, { global: { plugins: [pinia, router], stubs: { MediaUpload: { template: '<div />' } } } })
  await flushPromises()
  return { wrapper, router }
}

describe('workflow store', () => {
  it('loads independent markers and paginated feeds from real endpoint contracts', async () => {
    const store = useWorkflowStore()
    await store.load('1', { vpage: '2', dpage: '3' })
    expect(store.versions).toHaveLength(2)
    expect(store.summary.latest_approved_version.id).toBe(11)
    expect(store.summary.presented_version.id).toBe(10)
    expect(api.get).toHaveBeenCalledWith('versions/', { params: { project: '1', page: '2' } })
    expect(api.get).toHaveBeenCalledWith('deliveries/', { params: { project: '1', page: '3' } })
  })
  it('requires occurrence selection before querying recurring workflow summaries', async () => {
    setupResponses({ recurring: true })
    await useWorkflowStore().load('1')
    expect(useWorkflowStore().summary).toBeNull()
    expect(api.get).not.toHaveBeenCalledWith('projects/1/workflow/', expect.anything())
    await useWorkflowStore().load('1', { occurrence: '20' })
    expect(api.get).toHaveBeenCalledWith('versions/', { params: { project: '1', occurrence: '20', page: 1 } })
  })
  it('reloads and explains conflicts without silently retrying a write', async () => {
    const store = useWorkflowStore(); await store.load('1')
    api.post.mockRejectedValue({ response: { status: 409 } })
    expect(await store.act('versions/10/submit/', { expected_revision: 0 })).toBe(false)
    expect(store.actionError).toContain('تغيرت البيانات')
    expect(api.post).toHaveBeenCalledOnce()
    expect(store.summary).not.toBeNull()
  })
  it('ignores late responses after the workflow is left', async () => {
    let finish
    api.get.mockImplementation(url => url === 'projects/1/' ? new Promise(resolve => { finish = resolve }) : Promise.resolve(page([])))
    const store = useWorkflowStore(), pending = store.load('1')
    store.clear(); finish({ data: project }); await pending
    expect(store.project).toBeNull(); expect(store.versions).toEqual([])
  })
  it('prevents duplicate writes while a command is in flight', async () => {
    let finish
    api.post.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const store = useWorkflowStore(); await store.load('1')
    const pending = store.act('versions/10/submit/', {})
    expect(await store.act('versions/10/submit/', {})).toBe(false)
    finish({ data: {} }); await pending
    expect(api.post).toHaveBeenCalledOnce()
  })
})

describe('workflow interface', () => {
  it('shows three distinct version markers and explicit production status', async () => {
    const { wrapper } = await render()
    expect(wrapper.text()).toContain('آخر إصدار مرفوع')
    expect(wrapper.text()).toContain('آخر إصدار معتمد')
    expect(wrapper.text()).toContain('الإصدار المعروض للقيادة')
    expect(wrapper.text()).toContain('بانتظار التصوير')
    expect(wrapper.text()).toContain('إصدار 2')
    wrapper.unmount()
  })
  it('gives viewers read-only history and hides submission, review and delivery forms', async () => {
    useAuthStore().user = { role: 'viewer' }
    const { wrapper } = await render()
    expect(wrapper.find('form[aria-label="مراجعة الإصدار"]').exists()).toBe(false)
    expect(wrapper.find('form[aria-label="إصدار جديد"]').exists()).toBe(false)
    expect(wrapper.find('form[aria-label="تسجيل تسليم"]').exists()).toBe(false)
    expect(wrapper.findAll('button').some(button => button.text() === 'إرسال للمراجعة')).toBe(false)
    wrapper.unmount()
  })
  it('allows editors to submit while keeping reviews administrator-only', async () => {
    useAuthStore().user = { role: 'editor' }; api.post.mockResolvedValue({ data: {} })
    const { wrapper } = await render()
    expect(wrapper.find('form[aria-label="مراجعة الإصدار"]').exists()).toBe(false)
    await wrapper.findAll('button').find(button => button.text() === 'إرسال للمراجعة').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('versions/10/submit/', { expected_revision: 0 })
    wrapper.unmount()
  })
  it('creates a version from uploaded/selected real asset IDs and changelog', async () => {
    api.post.mockResolvedValue({ data: {} })
    const { wrapper } = await render()
    const picker = wrapper.findAllComponents(AssetPicker)
    picker[0].vm.$emit('update:modelValue', [{ id: 44, original_filename: 'output.mp4' }])
    picker[1].vm.$emit('update:modelValue', [{ id: 45, original_filename: 'source.jpg' }])
    await wrapper.get('form[aria-label="إصدار جديد"] textarea').setValue('إضافة تصوير جديد')
    await wrapper.get('form[aria-label="إصدار جديد"]').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('versions/', { project: 1, output_asset_id: 44, asset_ids: [45], changelog: 'إضافة تصوير جديد' })
    wrapper.unmount()
  })
  it.each([true, false])('keeps uploaded output independent of later project-version linking success=%s', async success => {
    const { wrapper } = await render()
    const uploaded = { id: 44, original_filename: 'accepted.mp4', processing_status: 'ready' }
    wrapper.findComponent(MediaUpload).vm.$emit('uploaded', uploaded)
    await flushPromises()
    if (success) api.post.mockResolvedValue({ data: {} })
    else api.post.mockRejectedValue({ response: { status: 400 } })
    await wrapper.get('form[aria-label="إصدار جديد"]').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('versions/', expect.objectContaining({ project: 1, output_asset_id: 44 }))
    expect(api.post.mock.calls.some(call => call[0].includes('upload'))).toBe(false)
    if (success) expect(wrapper.findAllComponents(AssetPicker)[0].props('modelValue')).toEqual([])
    else {
      expect(wrapper.findAllComponents(AssetPicker)[0].props('modelValue')).toEqual([uploaded])
      expect(wrapper.get('[role="alert"]').text()).toContain('تعذر تنفيذ الإجراء')
    }
    wrapper.unmount()
  })
  it('links to the dedicated folder and keeps the legacy scoped workflow URL working', async () => {
    setupResponses({ recurring: true })
    const { wrapper, router } = await render()
    expect(wrapper.get('.project-folder-table').text()).toContain('زيارة')
    await router.push(wrapper.get('.project-folder-table tbody a').attributes('href'))
    expect(router.currentRoute.value.name).toBe('folder-detail')
    expect(router.currentRoute.value.params.occurrenceId).toBe('20')
    await router.push('/projects/1/workflow?occurrence=20')
    await flushPromises()
    expect(router.currentRoute.value.query.occurrence).toBe('20')
    expect(api.get).toHaveBeenCalledWith('workflow-activities/', { params: { project: '1', occurrence: '20', page: 1 } })
    wrapper.unmount()
  })
  it('shows retryable connection errors without fabricating workflow data', async () => {
    api.get.mockRejectedValue(new Error('offline'))
    const { wrapper } = await render()
    expect(wrapper.get('[role="alert"]').text()).toContain('تعذر الاتصال')
    expect(wrapper.find('form[aria-label="تسجيل تسليم"]').exists()).toBe(false)
    wrapper.unmount()
  })
  it('creates projects through the existing API then opens their workflow', async () => {
    api.post.mockResolvedValue({ data: project })
    const { wrapper, router } = await render('/workflows', WorkflowsView)
    await wrapper.get('form input').setValue('مشروع جديد')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('projects/', expect.objectContaining({ name: 'مشروع جديد', project_type: 'ongoing' }))
    expect(router.currentRoute.value.path).toBe('/projects/1/workflow')
    wrapper.unmount()
  })
  it('guards the workflow routes with session authentication', async () => {
    useAuthStore().user = null
    for (const name of ['workflows', 'project-workflow']) {
      const route = routes.find(item => item.name === name)
      expect(await authGuard({ meta: route.meta, fullPath: route.path })).toMatchObject({ name: 'login' })
    }
  })
})

describe('review and comparison components', () => {
  it('reopens a completed decision instead of overwriting its review record', async () => {
    const wrapper = mount(VersionReviewPanel, { props: { version: approved, administrator: true } })
    expect(wrapper.get('select').element.value).toBe('pending')
    await wrapper.get('textarea').setValue('مراجعة إضافية')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('review')[0]).toEqual([{ status: 'pending', comment: 'مراجعة إضافية' }])
    wrapper.unmount()
  })
  it('loads paginated review history with reviewer, timestamp and comments', async () => {
    api.get.mockResolvedValue(page([{ id: 1, status: 'approved', reviewer_username: 'admin', reviewed_at: '2026-11-27T10:00:00Z', comment: '<script>example</script>' }]))
    const wrapper = mount(VersionReviewPanel, { props: { version: approved, administrator: false } })
    await wrapper.get('button').trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('admin')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(api.get).toHaveBeenCalledWith('versions/11/reviews/', { params: { page: 1 } })
    wrapper.unmount()
  })
  it('supports an image before/after slider using protected previews', async () => {
    api.get.mockResolvedValue({ data: { left: { version: draft, output: { media_type: 'image', preview_url: '/api/assets/5/preview/', original_filename: 'before.jpg' } }, right: { version: approved, output: { media_type: 'image', preview_url: '/api/assets/6/preview/', original_filename: 'after.jpg' } }, byte_identical: false, added_asset_ids: [], removed_asset_ids: [] } })
    const wrapper = mount(VersionComparison, { props: { versions: [draft, approved] } })
    const selects = wrapper.findAll('select'); await selects[0].setValue('10'); await selects[1].setValue('11')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(api.get).toHaveBeenCalledWith('versions/10/compare/', { params: { other: 11 } })
    expect(wrapper.findAll('img')).toHaveLength(2)
    await wrapper.get('input[type="range"]').setValue(70)
    expect(wrapper.findAll('img')[1].attributes('style')).toContain('70%')
    expect(wrapper.text()).toContain('لا يقيس التشابه البصري')
    wrapper.unmount()
  })
  it('selects assets from permission-scoped paginated search', async () => {
    api.get.mockResolvedValue(page([{ id: 50, original_filename: 'real-output.mp4' }]))
    const wrapper = mount(AssetPicker, { props: { modelValue: [], label: 'مخرج' } })
    await wrapper.get('button').trigger('click'); await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'real-output.mp4').trigger('click')
    expect(wrapper.emitted('update:modelValue')[0][0][0].id).toBe(50)
    expect(api.get).toHaveBeenCalledWith('assets/', { params: { q: '', page: 1, page_size: 10 } })
    wrapper.unmount()
  })
})
