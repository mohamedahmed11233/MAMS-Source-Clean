import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { routes } from '../router'
import { useAuthStore } from '../stores/auth'
import ProjectWorkflowView from '../views/ProjectWorkflowView.vue'
import ProjectMediaTab from '../components/ProjectMediaTab.vue'
import ProjectAssignmentsTab from '../components/ProjectAssignmentsTab.vue'
import AssetPicker from '../components/AssetPicker.vue'
vi.mock('../services/api', () => ({ api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }, setCsrfToken: vi.fn() }))
const page = (results = [], extra = {}) => ({ data: { results, count: results.length, next: null, previous: null, ...extra } })
const asset = id => ({ id, original_filename: `ملف-${id}.jpg`, media_type: 'image', thumbnail_url: `/api/assets/${id}/thumbnail/` })
let pinia, wrappers, project, versions, summary, assignments, deliveries, activities, occurrences, occurrence
beforeEach(() => {
  vi.resetAllMocks(); wrappers = []; pinia = createPinia(); setActivePinia(pinia)
  useAuthStore().user = { id: 1, role: 'administrator' }; useAuthStore().hydrated = true
  project = { id: 1, name: 'توثيق بناء المبنى الهندسي', project_type: 'ongoing', status: 'active', production_status: 'planned', assets: [1, 2], description: 'وصف فعلي', deadline: '2026-11-30T10:11:12.123Z' }
  project.can_edit_assets = true
  occurrence = { id: 20, assets: [2], can_edit_assets: true }
  versions = []; summary = { production_status: 'planned', latest_approved_version: null }; assignments = []; deliveries = []; activities = []; occurrences = []
  api.get.mockImplementation((url, config) => {
    if (url === 'projects/1/') return Promise.resolve({ data: structuredClone(project) })
    if (url === 'projects/1/workflow/') return Promise.resolve({ data: structuredClone(summary) })
    if (/^assets\/\d+\/$/.test(url)) return Promise.resolve({ data: asset(Number(url.split('/')[1])) })
    if (url === 'occurrences/20/') return Promise.resolve({ data: structuredClone(occurrence) })
    if (url === 'versions/') return Promise.resolve(page(versions))
    if (url === 'occurrences/') return Promise.resolve(page(occurrences))
    if (url === 'assignments/') return Promise.resolve(page(assignments))
    if (url === 'deliveries/') return Promise.resolve(page(deliveries))
    if (url === 'workflow-activities/') return Promise.resolve(page(activities, { next: 'next-page' }))
    if (url === 'assignees/') return Promise.resolve(config?.params.page === 1 ? page([{ id: 1, username: 'admin', first_name: 'مدير' }], { next: 'page2' }) : page([{ id: 2, username: 'editor', first_name: 'محرر' }]))
    return Promise.resolve(page())
  })
  api.post.mockImplementation(async (url, data) => {
    const target = url === 'projects/1/link-assets/' ? project : url === 'occurrences/20/link-assets/' ? occurrence : null
    if (target) target.assets = [...new Set([...target.assets, ...data.asset_ids])]
    return { data: target ? { linked: data.asset_ids } : {} }
  })
  api.patch.mockImplementation(async (url, data) => { if (url === 'projects/1/') Object.assign(project, data); return { data: {} } })
  api.delete.mockImplementation(async url => {
    const match = /^(projects\/1|occurrences\/20)\/asset-links\/(\d+)\/$/.exec(url)
    if (match) {
      const target = match[1] === 'projects/1' ? project : occurrence
      target.assets = target.assets.filter(id => id !== Number(match[2]))
    }
    return { data: {} }
  })
})
afterEach(() => wrappers.forEach(wrapper => wrapper.unmount()))
function track(wrapper) { wrappers.push(wrapper); return wrapper }
const button = (wrapper, text) => wrapper.findAll('button').find(item => item.text().trim() === text)
async function render(path = '/projects/1/workflow') {
  const router = createRouter({ history: createMemoryHistory(), routes }); await router.push(path); await router.isReady()
  const wrapper = track(mount(ProjectWorkflowView, { global: { plugins: [pinia, router], stubs: { MediaUpload: true, OccurrenceReferences: true } } })); await flushPromises(); return { wrapper, router }
}
async function tab(wrapper, name) { await wrapper.get(`#project-tab-${name}`).trigger('click'); await flushPromises() }
async function media(props = {}) { const wrapper = track(mount(ProjectMediaTab, { props: { projectId: 1, canEdit: true, ...props }, global: { stubs: { RouterLink: { template: '<a><slot /></a>' } } } })); await flushPromises(); return wrapper }

describe('Project Details variants', () => {
  it('uses the approved RTL hierarchy and five tabs, without an ongoing occurrence selector', async () => {
    const { wrapper } = await render()
    expect(wrapper.get('.project-details').attributes('dir')).toBe('rtl')
    expect(wrapper.get('h1').text()).toBe(project.name)
    expect(wrapper.findAll('[role=tab]').map(item => item.text())).toEqual(['الوسائط', 'النسخ والمراجعات', 'التكليفات', 'التسليم', 'النشاط'])
    expect(wrapper.find('#project-occurrence').exists()).toBe(false)
    expect(wrapper.text()).toContain('لا توجد نسخ بعد')
  })
  it('opens the shared uploader for the selected occurrence and refreshes only that scope after linking', async () => {
    project.project_type = 'recurring_occasion'
    project.is_sensitive = true
    occurrences = [{ id: 20, title: 'WF-TEST مجلد', state: 'planned' }]
    const { wrapper } = await render('/projects/1/workflow?occurrence=20')
    await tab(wrapper, 'media')
    const details = wrapper.get('.project-context-upload')
    details.element.open = true
    await details.trigger('toggle')
    const uploader = wrapper.getComponent({ name: 'MediaUpload' })
    expect(uploader.props()).toMatchObject({
      projectId: 1, occurrenceId: 20, contextLabel: 'WF-TEST مجلد', requiredSensitive: true,
    })
    api.get.mockClear()
    uploader.vm.$emit('links-updated')
    await flushPromises()
    expect(api.get.mock.calls.map(([url]) => url)).toEqual(['occurrences/20/', 'assets/2/'])
  })
  it('keeps a validated deep-linked occurrence as the target outside the dropdown page', async () => {
    project.project_type = 'recurring_occasion'
    const { wrapper } = await render('/projects/1/workflow?occurrence=20')
    await tab(wrapper, 'media')
    const details = wrapper.get('.project-context-upload')
    details.element.open = true
    await details.trigger('toggle')
    expect(wrapper.getComponent({ name: 'MediaUpload' }).props()).toMatchObject({
      occurrenceId: 20, contextLabel: 'مجلد رقم 20',
    })
  })
  it('opens the existing version form from the empty state', async () => {
    const { wrapper } = await render(); await wrapper.findAll('button').find(item => item.text() === 'نسخة جديدة').trigger('click')
    expect(wrapper.get('details.project-version-form').element.open).toBe(true)
    expect(wrapper.find('form[aria-label="إصدار جديد"]').exists()).toBe(true)
  })
  it('disables delivery creation when no approved version exists', async () => {
    const { wrapper } = await render(); await tab(wrapper, 'delivery')
    expect(wrapper.text()).toContain('لا توجد نسخة معتمدة للتسليم')
    expect(wrapper.get('fieldset').element.disabled).toBe(true)
    await wrapper.get('form[aria-label="تسجيل تسليم"]').trigger('submit'); expect(api.post).not.toHaveBeenCalled()
  })
  it('registers delivery with an approved version and independent recipient/kind/notes', async () => {
    summary.latest_approved_version = { id: 9, number: 3, approval_status: 'approved' }
    const { wrapper } = await render(); await tab(wrapper, 'delivery')
    const form = wrapper.get('form[aria-label="تسجيل تسليم"]')
    await form.findAll('select')[0].setValue('9'); await form.get('input').setValue('القيادة'); await form.findAll('select')[1].setValue('internal_delivery'); await form.get('textarea').setValue('ملاحظات فعلية'); await form.trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('deliveries/', { version: 9, recipient: 'القيادة', kind: 'internal_delivery', notes: 'ملاحظات فعلية' })
  })
  it.each(['complete', 'cancel'])('uses the existing %s action and revision for pending delivery only', async action => {
    deliveries = [{ id: 5, version_number: 2, recipient: 'المستلم', kind: 'internal_presentation', status: 'pending', workflow_revision: 4 }, { id: 6, status: 'delivered' }, { id: 7, status: 'cancelled' }]
    const { wrapper } = await render(); await tab(wrapper, 'delivery')
    expect(wrapper.findAll('.project-delivery-list button')).toHaveLength(2)
    await button(wrapper, action === 'complete' ? 'إتمام' : 'إلغاء').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith(`deliveries/5/${action}/`, { expected_revision: 4 })
    expect(wrapper.text()).toContain('تم التسليم'); expect(wrapper.text()).toContain('ملغى')
  })
  it('shows actor/action/date without avatars and preserves activity pagination', async () => {
    activities = [{ id: 1, actor_username: 'مدير فعلي', action: 'version_created', created_at: '2026-11-30T10:00:00Z' }]
    const { wrapper, router } = await render(); await tab(wrapper, 'activity')
    expect(wrapper.get('.project-activity').text()).toContain('مدير فعلي · إنشاء إصدار')
    expect(wrapper.get('.project-activity time').attributes('datetime')).toBe(activities[0].created_at)
    expect(wrapper.find('.project-activity img').exists()).toBe(false)
    await button(wrapper, 'النشاط التالي').trigger('click'); await flushPromises()
    expect(router.currentRoute.value.query.apage).toBe('2')
    expect(api.get).toHaveBeenCalledWith('workflow-activities/', { params: { project: '1', page: '2' } })
    expect(wrapper.get('#project-tab-activity').attributes('aria-selected')).toBe('true')
  })
  it('scopes recurring media and assignments to the selected occurrence', async () => {
    project.project_type = 'recurring_occasion'; occurrences = [{ id: 20, title: 'الجمعة', state: 'planned', starts_at: '2026-11-30T10:00:00Z' }]
    const { wrapper } = await render('/projects/1/workflow?occurrence=20'); await tab(wrapper, 'media')
    expect(api.get).toHaveBeenCalledWith('occurrences/20/')
    expect(wrapper.findAll('.project-media-card')).toHaveLength(1)
    await tab(wrapper, 'assignments')
    expect(api.get).toHaveBeenCalledWith('assignments/', { params: { occurrence: 20, page: 1 } })
  })
  it('gives Viewer read-only tabs and never calls the Editor/Admin assignee API', async () => {
    useAuthStore().user = { role: 'viewer' }; assignments = [{ id: 1, user: 2, role: 'editor', notes: '' }]
    const { wrapper } = await render()
    for (const name of ['versions', 'media', 'assignments', 'delivery', 'activity']) {
      await tab(wrapper, name)
      expect(wrapper.findAll('button').some(item => /^(نسخة جديدة|تكليف جديد|ربط ملفات|تعديل|أرشفة|حذف|إتمام|إلغاء|تسجيل القرار|تحديث الإنتاج)$/.test(item.text().trim()))).toBe(false)
    }
    expect(api.get.mock.calls.some(([url]) => url === 'assignees/')).toBe(false)
    await tab(wrapper, 'media')
    expect(wrapper.find('.project-context-upload').exists()).toBe(false)
    expect(api.post).not.toHaveBeenCalled(); expect(api.patch).not.toHaveBeenCalled()
  })
  it('exposes a loading state until responses settle', async () => {
    let finish; api.get.mockImplementation(url => url === 'projects/1/' ? new Promise(resolve => { finish = resolve }) : Promise.resolve(page()))
    const { wrapper } = await render(); expect(wrapper.text()).toContain('جارٍ تحميل المشروع')
    expect(wrapper.find('h1').exists()).toBe(false); finish({ data: { ...project, project_type: 'recurring_occasion' } }); await flushPromises()
  })
  it('recovers from a failed project load using Retry', async () => {
    api.get.mockRejectedValueOnce(new Error('offline')); const { wrapper } = await render()
    expect(wrapper.get('[role=alert]').text()).toContain('تعذر تحميل المشروع')
    await button(wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises(); expect(wrapper.get('h1').text()).toBe(project.name)
  })
  it('uses RTL arrow-key navigation on tabs', async () => {
    const { wrapper } = await render(); await wrapper.get('#project-tab-versions').trigger('keydown', { key: 'ArrowLeft' }); await flushPromises()
    expect(wrapper.get('#project-tab-assignments').attributes('aria-selected')).toBe('true')
  })
  it('preserves the unchanged deadline precision when editing metadata', async () => {
    const { wrapper } = await render(); await button(wrapper, 'تعديل').trigger('click')
    const form = wrapper.get('form[aria-label="تعديل المشروع"]'); await form.get('input').setValue('اسم معدل'); await form.trigger('submit'); await flushPromises()
    expect(api.patch).toHaveBeenCalledWith('projects/1/', { name: 'اسم معدل', description: 'وصف فعلي' })
  })
  it('requires explicit confirmation before archiving or recycling', async () => {
    const { wrapper } = await render(); await button(wrapper, 'أرشفة').trigger('click'); expect(api.patch).not.toHaveBeenCalled()
    await button(wrapper, 'تأكيد').trigger('click'); await flushPromises(); expect(api.patch).toHaveBeenCalledWith('projects/1/', { status: 'archived' })
    await button(wrapper, 'حذف').trigger('click'); expect(api.delete).not.toHaveBeenCalled()
    await button(wrapper, 'رجوع').trigger('click'); expect(api.delete).not.toHaveBeenCalled()
  })
  it('recycles only the project on confirmation and returns to the projects list', async () => {
    const { wrapper, router } = await render(); await button(wrapper, 'حذف').trigger('click'); await button(wrapper, 'تأكيد').trigger('click'); await flushPromises()
    expect(api.delete).toHaveBeenCalledWith('projects/1/'); expect(api.delete).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/workflows')
  })
})

describe('Direct project media links', () => {
  it('renders compact actual assets and falls back when a thumbnail fails', async () => {
    const wrapper = await media(); expect(wrapper.findAll('.project-media-card')).toHaveLength(2)
    await wrapper.findAll('img')[0].trigger('error'); expect(wrapper.text()).toContain('المعاينة غير متاحة')
    expect(wrapper.findAll('.project-media-caption')[0].text()).toContain('ملف-1.jpg')
  })
  it('adds selected IDs without discarding existing associations', async () => {
    const wrapper = await media(); await button(wrapper, 'ربط ملفات').trigger('click')
    wrapper.findComponent(AssetPicker).vm.$emit('update:modelValue', [asset(3)]); await flushPromises()
    await button(wrapper, 'حفظ الربط').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('projects/1/link-assets/', { asset_ids: [3] })
    expect(api.patch).not.toHaveBeenCalled()
    expect(project.assets).toEqual([1, 2, 3]); expect(wrapper.text()).toContain('تم ربط الملفات')
  })
  it('unlinks only the chosen direct association, keeping off-page IDs and original files', async () => {
    project.assets = Array.from({ length: 10 }, (_, i) => i + 1)
    const wrapper = await media(); expect(wrapper.findAll('.project-media-card')).toHaveLength(8)
    await wrapper.findAll('.project-unlink')[0].trigger('click'); await flushPromises()
    expect(api.delete).toHaveBeenCalledExactlyOnceWith('projects/1/asset-links/1/')
    expect(project.assets).toEqual([2, 3, 4, 5, 6, 7, 8, 9, 10])
    expect(wrapper.text()).toContain('الملف الأصلي محفوظ')
  })
  it('does not show fake cards for an empty project', async () => {
    project.assets = []; const wrapper = await media()
    expect(wrapper.text()).toContain('لا توجد ملفات مرتبطة'); expect(wrapper.find('img').exists()).toBe(false)
  })
  it('keeps denied link writes as errors, not successes', async () => {
    const wrapper = await media(); api.delete.mockRejectedValue({ response: { status: 403 } })
    await wrapper.findAll('.project-unlink')[0].trigger('click'); await flushPromises()
    expect(wrapper.get('[role=alert]').text()).toContain('ليس لديك صلاحية'); expect(wrapper.find('.project-feedback').exists()).toBe(false)
  })
  it('does not replace the list when unlinking after another user links an asset', async () => {
    const wrapper = await media(); project.assets = [1, 2, 7]
    await wrapper.findAll('.project-unlink')[0].trigger('click'); await flushPromises()
    expect(api.delete).toHaveBeenCalledExactlyOnceWith('projects/1/asset-links/1/')
    expect(api.patch).not.toHaveBeenCalled()
    expect(project.assets).toEqual([2, 7])
  })
  it('adds and unlinks in the occurrence without changing direct project links', async () => {
    const wrapper = await media({ occurrenceId: 20 }); await button(wrapper, 'ربط ملفات').trigger('click')
    wrapper.findComponent(AssetPicker).vm.$emit('update:modelValue', [asset(3)]); await flushPromises()
    await button(wrapper, 'حفظ الربط').trigger('click'); await flushPromises()
    await wrapper.find('.project-unlink').trigger('click'); await flushPromises()
    expect(api.post).toHaveBeenCalledExactlyOnceWith('occurrences/20/link-assets/', { asset_ids: [3] })
    expect(api.delete).toHaveBeenCalledExactlyOnceWith('occurrences/20/asset-links/2/')
    expect(occurrence.assets).toEqual([3]); expect(project.assets).toEqual([1, 2])
  })
  it.each([false, true])('checks target editing for an Editor (occurrence: %s)', async recurring => {
    useAuthStore().user = { role: 'editor' }
    const target = recurring ? occurrence : project
    const path = recurring ? '/projects/1/workflow?occurrence=20' : '/projects/1/workflow'
    if (recurring) project.project_type = 'recurring_occasion'
    target.can_edit_assets = false
    const { wrapper } = await render(path); await tab(wrapper, 'media')
    expect(wrapper.find('.project-media-card').exists()).toBe(true)
    expect(wrapper.find('.project-context-upload').exists()).toBe(false)
    expect(wrapper.find('.project-unlink').exists()).toBe(false)
    expect(button(wrapper, 'ربط ملفات')).toBeUndefined()
    await tab(wrapper, 'versions')
    target.can_edit_assets = true
    await tab(wrapper, 'media')
    expect(wrapper.find('.project-context-upload').exists()).toBe(true)
    expect(wrapper.find('.project-unlink').exists()).toBe(true)
    expect(button(wrapper, 'ربط ملفات')).toBeDefined()
  })
  it('recovers from media-fetch errors using Retry without fabricated cards', async () => {
    api.get.mockRejectedValueOnce(new Error('offline')); const wrapper = await media()
    expect(wrapper.find('.project-media-card').exists()).toBe(false)
    await button(wrapper, 'إعادة المحاولة').trigger('click'); await flushPromises(); expect(wrapper.findAll('.project-media-card')).toHaveLength(2)
  })
  it('ignores late media responses after unmount', async () => {
    let finish; api.get.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const wrapper = track(mount(ProjectMediaTab, { props: { projectId: 1 } })); wrapper.unmount()
    finish({ data: { assets: [] } }); await flushPromises(); expect(api.get).toHaveBeenCalledTimes(1)
  })
})

describe('Assignment table', () => {
  it('uses the exact four columns and paginated real user lookup', async () => {
    assignments = [{ id: 5, user: 2, role: 'editor', due_at: null, notes: 'تكليف فعلي' }]
    const { wrapper } = await render(); await tab(wrapper, 'assignments')
    expect(wrapper.findAll('th').map(item => item.text())).toEqual(['المستخدم', 'الدور', 'تاريخ الاستحقاق', 'ملاحظات'])
    expect(wrapper.get('tbody').text()).toContain('محرر'); expect(wrapper.get('tbody').text()).toContain('مونتير')
    expect(api.get).toHaveBeenCalledWith('assignees/', { params: { page: 2 } })
  })
  it('posts exactly one assignment target with user, role, due date and notes', async () => {
    const { wrapper } = await render(); await tab(wrapper, 'assignments'); await button(wrapper, 'تكليف جديد').trigger('click')
    const form = wrapper.get('form[aria-label="تكليف جديد"]'); await form.findAll('select')[0].setValue('2'); await form.findAll('select')[1].setValue('editor'); await form.get('input').setValue('2026-12-01T11:30'); await form.get('textarea').setValue('تحرير الفيديو'); await form.trigger('submit'); await flushPromises()
    expect(api.post).toHaveBeenCalledWith('assignments/', { project: 1, user: 2, role: 'editor', due_at: new Date('2026-12-01T11:30').toISOString(), notes: 'تحرير الفيديو' })
  })
  it('keeps assignment inputs on server validation failure without claiming success', async () => {
    const { wrapper } = await render(); await tab(wrapper, 'assignments'); await button(wrapper, 'تكليف جديد').trigger('click')
    const form = wrapper.get('form[aria-label="تكليف جديد"]'); await form.findAll('select')[0].setValue('2'); await form.get('textarea').setValue('ملاحظات محفوظة في النموذج')
    api.post.mockRejectedValue({ response: { status: 400 } }); await form.trigger('submit'); await flushPromises()
    expect(wrapper.get('form[aria-label="تكليف جديد"] textarea').element.value).toBe('ملاحظات محفوظة في النموذج')
    expect(wrapper.find('.project-feedback').exists()).toBe(false); expect(wrapper.find('[role=alert]').exists()).toBe(true)
  })
  it('shows safe ID fallback for viewers without leaking the user directory', async () => {
    const wrapper = track(mount(ProjectAssignmentsTab, { props: { projectId: 1, canEdit: false } })); assignments = [{ id: 5, user: 7, role: 'photographer' }]
    // Start with the fixture in the response rather than injecting a display name.
    await flushPromises(); await wrapper.setProps({ projectId: 2 }); await flushPromises()
    expect(wrapper.text()).toContain('مستخدم رقم 7'); expect(api.get.mock.calls.some(([url]) => url === 'assignees/')).toBe(false)
  })
  it('does not request the directory after the tab unmounts while loading', async () => {
    let finish; api.get.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const wrapper = track(mount(ProjectAssignmentsTab, { props: { projectId: 1, canEdit: true } })); wrapper.unmount(); finish(page()); await flushPromises()
    expect(api.get).toHaveBeenCalledTimes(1)
  })
})
