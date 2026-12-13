import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount, flushPromises } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppLayout from '../components/AppLayout.vue'
import App from '../App.vue'
import DashboardView from '../views/DashboardView.vue'
import { routes, authGuard } from '../router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { useDashboardStore } from '../stores/dashboard'

vi.mock('../services/api', () => ({
  api: { get: vi.fn(), post: vi.fn() }, setCsrfToken: vi.fn(),
  roleLabels: { administrator: 'مدير النظام', editor: 'محرر', viewer: 'مشاهد' },
}))
let pinia
beforeEach(() => {
  vi.resetAllMocks()
  pinia = createPinia(); setActivePinia(pinia)
  const auth = useAuthStore(); auth.user = { id: 7, role: 'editor', first_name: 'أحمد', username: 'editor' }; auth.hydrated = true
  api.get.mockResolvedValue({ data: { results: [] } })
})
async function render(component, path = '/dashboard', slots = {}) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  const wrapper = mount(component, { attachTo: document.body, global: { plugins: [pinia, router] }, slots })
  return { wrapper, router }
}

describe('real-data Dashboard', () => {
  it('protects Dashboard and keeps health and login public', async () => {
    const auth = useAuthStore(); auth.user = null
    expect(routes.find(item => item.path === '/system-status').meta?.requiresAuth).toBeUndefined()
    expect(routes.find(item => item.path === '/login').meta).toBeUndefined()
    expect(await authGuard({ meta: { requiresAuth: true }, fullPath: '/dashboard' })).toEqual({ name: 'login', query: { redirect: '/dashboard' } })
    auth.user = { id: 2, role: 'viewer' }
    expect(await authGuard({ meta: { requiresAuth: true }, fullPath: '/dashboard' })).toBe(true)
  })
  it('renders neither a temporary shell nor the status page while resolving the homepage', async () => {
    const auth = useAuthStore()
    auth.user = null
    auth.hydrated = false
    let settleSession
    api.get.mockImplementation(url => url === 'auth/session/'
      ? new Promise(resolve => { settleSession = resolve })
      : Promise.resolve({ data: { items: [] } }))
    const router = createRouter({ history: createMemoryHistory(), routes })
    router.beforeEach(authGuard)
    const wrapper = mount(App, { global: { plugins: [pinia, router] } })
    try {
      const initialNavigation = router.push('/')
      await flushPromises()
      expect(wrapper.find('header').exists()).toBe(false)
      settleSession({ data: { user: null } })
      await initialNavigation
      expect(router.currentRoute.value.fullPath).toBe('/login?redirect=/dashboard')
      expect(wrapper.find('.login-screen').exists()).toBe(true)
    } finally { wrapper.unmount() }
  })
  it('renders permission-scoped records, real filenames/statuses and only active projects', async () => {
    api.get.mockImplementation(async url => ({ data: { results: url === 'assets/' ? [
      { id: 42, original_filename: 'مادة <script>.mp4', media_type: 'video', duration_seconds: '82.500', uploader: { username: 'editor' }, thumbnail_url: '/api/assets/42/thumbnail/', preview_url: '/api/assets/42/preview/', is_sensitive: true },
    ] : [
      { id: 12, name: 'مشروع فعلي', status: 'active', production_status: 'editing', updated_at: '2026-11-27T08:00:00Z' },
      { id: 13, name: 'مشروع مؤرشف', status: 'archived' },
    ] } }))
    const { wrapper } = await render(DashboardView); await flushPromises()
    expect(api.get).toHaveBeenCalledWith('assets/', { params: { page_size: 7, ordering: 'newest' } })
    expect(wrapper.text()).toContain('مادة <script>.mp4')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.text()).toContain('01:22')
    expect(wrapper.text()).toContain('مقيّد')
    expect(wrapper.text()).toContain('مشروع فعلي')
    expect(wrapper.text()).not.toContain('مشروع مؤرشف')
    expect(wrapper.text()).toContain('في المونتاج')
    expect(wrapper.find('a[href="/assets/42"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('عناصر مثبّتة')
    wrapper.unmount()
  })
  it('renders loading, honest empty results and role-appropriate upload actions', async () => {
    const pending = []
    api.get.mockImplementation(() => new Promise(resolve => { pending.push(resolve) }))
    useAuthStore().user = { id: 8, role: 'viewer', username: 'viewer' }
    const { wrapper } = await render(DashboardView)
    expect(wrapper.text()).toContain('جارٍ تحميل المواد')
    expect(wrapper.find('a[href="/upload"]').exists()).toBe(false)
    pending.forEach(finish => finish({ data: { results: [] } })); await flushPromises()
    expect(wrapper.text()).toContain('لا توجد أصول إعلامية')
    expect(wrapper.text()).not.toContain('نسخة 12')
    wrapper.unmount()
  })
  it('keeps section errors independent and retries without fake records', async () => {
    api.get.mockRejectedValue(new Error('offline'))
    const { wrapper } = await render(DashboardView); await flushPromises()
    expect(wrapper.findAll('[role="alert"]').length).toBe(2)
    api.get.mockResolvedValue({ data: { results: [] } })
    await wrapper.find('[role="alert"] button').trigger('click'); await flushPromises()
    expect(wrapper.text()).toContain('لا توجد أصول إعلامية')
    expect(wrapper.text()).toContain('تعذر تحميل البيانات')
    wrapper.unmount()
  })
  it('ignores late responses after session changes or store disposal', async () => {
    let finish
    api.get.mockImplementation(() => new Promise(resolve => { finish = resolve }))
    const store = useDashboardStore(), request = store.loadPart('media', 'assets/')
    store.clear()
    finish({ data: { results: [{ id: 99 }] } }); await request
    expect(store.media.rows).toEqual([])
    const next = store.loadPart('projects', 'projects/')
    useAuthStore().user = { id: 9, role: 'viewer' }
    finish({ data: { results: [{ id: 88 }] } }); await next
    expect(store.projects.rows).toEqual([])
  })
})

describe('shared institutional layout', () => {
  it.each(['viewer', 'editor', 'administrator'])('signs out a %s from the header with the account menu closed', async role => {
    const auth = useAuthStore()
    auth.user = { id: 7, role, username: role }
    api.post.mockResolvedValue({ status: 204 })
    const { wrapper, router } = await render(AppLayout, '/library')
    expect(wrapper.get('.mams-profile-menu').element.open).toBe(false)
    const logout = wrapper.get('.mams-header .mams-logout')
    expect(logout.text()).toContain('تسجيل الخروج')
    expect(logout.element.closest('details')).toBeNull()
    await logout.trigger('click')
    await flushPromises()
    expect(api.post).toHaveBeenCalledExactlyOnceWith('auth/logout/')
    expect(auth.user).toBeNull()
    expect(router.currentRoute.value.name).toBe('login')
    wrapper.unmount()
  })

  it('searches existing media routes and does not request Admin data for editors', async () => {
    const { wrapper, router } = await render(AppLayout, '/dashboard', { default: '<h1>محتوى الصفحة</h1>' })
    await flushPromises()
    expect(api.get).toHaveBeenCalledWith('notifications/', { params: {} })
    expect(api.get).not.toHaveBeenCalledWith('security/backups/', expect.anything())
    expect(wrapper.find('a[href="/users"]').exists()).toBe(false)
    expect(wrapper.get('.mams-nav .active').text()).toContain('لوحة التحكم')
    await wrapper.get('input').setValue('تصوير')
    await wrapper.get('form').trigger('submit'); await flushPromises()
    expect(router.currentRoute.value.path).toBe('/library')
    expect(router.currentRoute.value.query.q).toBe('تصوير')
    wrapper.unmount()
  })
  it('shows only actual backup outcomes and unread notification indicators for Admin', async () => {
    useAuthStore().user = { id: 1, role: 'administrator', username: 'admin' }
    api.get.mockImplementation(async url => ({ data: { results: url === 'notifications/' ? [{ id: 2, read_at: null }] : [] } }))
    const { wrapper } = await render(AppLayout); await flushPromises()
    expect(wrapper.text()).toContain('لا توجد نسخة مؤكدة')
    expect(wrapper.find('.mams-dot.healthy').exists()).toBe(false)
    expect(wrapper.find('.mams-unread').exists()).toBe(true)
    expect(wrapper.find('a[href="/security"]').exists()).toBe(true)
    wrapper.unmount()
  })
  it('keeps the production links ordered and puts admin-only navigation in its designated places', async () => {
    useAuthStore().user = { id: 1, role: 'administrator', username: 'admin' }
    const { wrapper } = await render(AppLayout)
    const sidebar = wrapper.get('.mams-sidebar')
    expect(sidebar.findAll('nav:first-of-type a').map(link => link.get('span:last-child').text())).toEqual([
      'لوحة التحكم', 'المكتبة', 'المشاريع', 'التقويم', 'رفع ملفات', 'التسليمات', 'سلة المحذوفات',
    ])
    expect(sidebar.get('a[href="/security?tab=recycle"]').text()).toContain('سلة المحذوفات')
    expect(sidebar.get('.mams-sidebar-bottom a').text()).toContain('الإدارة')
    expect(sidebar.find('a[href="/users"]').exists()).toBe(false)
    expect(sidebar.find('a[href="/profile"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it.each(['editor', 'viewer'])('keeps profile and system status in the header for %s', async role => {
    useAuthStore().user = { id: 7, role, username: role }
    const { wrapper, router } = await render(AppLayout)
    expect(wrapper.find('.mams-sidebar-bottom').exists()).toBe(false)
    expect(wrapper.find('.mams-sidebar a[href="/security?tab=recycle"]').exists()).toBe(false)
    expect(wrapper.find('.mams-sidebar a[href="/upload"]').exists()).toBe(role === 'editor')
    const menu = wrapper.get('.mams-profile-menu')
    expect(menu.get('a[href="/profile"]').text()).toContain('حسابي')
    menu.element.open = true
    await menu.get('a[href="/system-status"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/system-status')
    expect(menu.element.open).toBe(false)
    wrapper.unmount()
  })

  it('opens and closes the mobile drawer with Escape and restores focus', async () => {
    const original = window.matchMedia
    window.matchMedia = vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    const { wrapper } = await render(AppLayout); await flushPromises()
    await wrapper.get('[aria-controls="app-sidebar"]').trigger('click')
    expect(wrapper.get('aside').attributes('aria-modal')).toBe('true')
    expect(wrapper.get('aside').classes()).toContain('is-open')
    await wrapper.trigger('keydown', { key: 'Escape' }); await flushPromises()
    expect(wrapper.get('[aria-controls="app-sidebar"]').attributes('aria-expanded')).toBe('false')
    expect(document.activeElement).toBe(wrapper.get('[aria-controls="app-sidebar"]').element)
    wrapper.unmount(); window.matchMedia = original
    expect(document.body.style.overflow).not.toBe('hidden')
  })
})
