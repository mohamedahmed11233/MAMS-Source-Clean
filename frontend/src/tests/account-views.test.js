import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginView from '../views/LoginView.vue'
import ProfileView from '../views/ProfileView.vue'
import UsersView from '../views/UsersView.vue'
import { useAuthStore } from '../stores/auth'
import { api } from '../services/api'

vi.mock('../services/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn() }, setCsrfToken: vi.fn(),
  roleLabels: { administrator: 'مدير النظام', editor: 'محرر', viewer: 'مشاهد' },
  formError: () => 'تعذر حفظ البيانات.',
}))
let pinia
beforeEach(() => { vi.resetAllMocks(); pinia = createPinia(); setActivePinia(pinia) })
const user = { id: 1, username: 'admin', first_name: 'أحمد', last_name: '', email: '', role: 'administrator', is_active: true }
async function render(component) {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/login', component: LoginView }, { path: '/profile', component: ProfileView },
    { path: '/users', component: UsersView },
  ] })
  await router.push('/login')
  return mount(component, { global: { plugins: [pinia, router] } })
}

describe('account interfaces', () => {
  it('submits login and clears the password from the form', async () => {
    api.get.mockResolvedValue({ data: { user: null, csrfToken: 'csrf' } })
    api.post.mockResolvedValue({ data: { user, csrfToken: 'new' } })
    const wrapper = await render(LoginView)
    await wrapper.get('input[name="username"]').setValue('admin')
    await wrapper.get('input[type="password"]').setValue('Secret-password-42!')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('auth/login/', { username: 'admin', password: 'Secret-password-42!' })
    expect(wrapper.get('input[type="password"]').element.value).toBe('')
    wrapper.unmount()
  })
  it('loads and saves profile data', async () => {
    useAuthStore().user = user
    api.get.mockResolvedValue({ data: user })
    api.patch.mockResolvedValue({ data: { ...user, first_name: 'محمد' } })
    const wrapper = await render(ProfileView)
    await flushPromises()
    await wrapper.findAll('input')[0].setValue('محمد')
    await wrapper.findAll('form')[0].trigger('submit')
    await flushPromises()
    expect(api.patch).toHaveBeenCalledWith('auth/profile/', expect.objectContaining({ first_name: 'محمد' }))
    expect(wrapper.get('[role="status"]').text()).toContain('تم حفظ')
    wrapper.unmount()
  })
  it('validates password confirmation before calling the API', async () => {
    useAuthStore().user = user
    api.get.mockResolvedValue({ data: user })
    const wrapper = await render(ProfileView)
    await flushPromises()
    const passwords = wrapper.findAll('input[type="password"]')
    await passwords[0].setValue('old')
    await passwords[1].setValue('New-password-84!')
    await passwords[2].setValue('mismatch')
    await wrapper.findAll('form')[1].trigger('submit')
    expect(api.post).not.toHaveBeenCalled()
    expect(wrapper.get('[role="alert"]').text()).toContain('غير متطابقتين')
    wrapper.unmount()
  })
  it('displays paginated users and creates an account with a real API request', async () => {
    useAuthStore().user = user
    api.get.mockResolvedValue({ data: { results: [user], count: 1 } })
    api.post.mockResolvedValue({ data: {} })
    const wrapper = await render(UsersView)
    await flushPromises()
    expect(wrapper.text()).toContain('admin')
    expect(wrapper.text()).toContain('مدير النظام')
    await wrapper.findAll('button').find(button => button.text() === 'إضافة مستخدم').trigger('click')
    const inputs = wrapper.findAll('input')
    await inputs[0].setValue('WF-TEST-new-user')
    await wrapper.get('input[type="password"]').setValue('New-password-84!')
    await inputs[2].setValue('WF-TEST الاسم المعروض')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('users/', {
      username: 'WF-TEST-new-user', password: 'New-password-84!', role: 'viewer',
      first_name: 'WF-TEST الاسم المعروض',
    })
    expect(wrapper.find('form').exists()).toBe(false)
    wrapper.unmount()
  })
  it('shows empty and error states without sample accounts', async () => {
    api.get.mockResolvedValueOnce({ data: { results: [], count: 0 } })
    const wrapper = await render(UsersView)
    await flushPromises()
    expect(wrapper.text()).toContain('لا توجد حسابات')
    wrapper.unmount()
    api.get.mockRejectedValueOnce(new Error('offline'))
    const errorView = await render(UsersView)
    await flushPromises()
    expect(errorView.get('[role="alert"]').exists()).toBe(true)
    expect(errorView.text()).toContain('إعادة المحاولة')
    errorView.unmount()
  })
  it('edits roles and resets a password without retaining it in the form', async () => {
    useAuthStore().user = user
    const editor = { ...user, id: 2, username: 'editor', role: 'editor' }
    api.get.mockResolvedValue({ data: { results: [editor], count: 1 } })
    api.patch.mockResolvedValue({ data: editor })
    api.post.mockResolvedValue({ data: {} })
    const wrapper = await render(UsersView)
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text().startsWith('تعديل')).trigger('click')
    await wrapper.get('select').setValue('viewer')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.patch).toHaveBeenCalledWith('users/2/', expect.objectContaining({ role: 'viewer' }))
    await wrapper.findAll('button').find(button => button.text().startsWith('إعادة تعيين')).trigger('click')
    await wrapper.findAll('input[type="password"]')[0].setValue('New-password-42!')
    await wrapper.findAll('input[type="password"]')[1].setValue('New-password-42!')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('users/2/password/', {
      new_password: 'New-password-42!', new_password_confirm: 'New-password-42!',
    })
    expect(wrapper.find('input[type="password"]').exists()).toBe(false)
    wrapper.unmount()
  })
  it('hides editing controls when the profile could not be loaded', async () => {
    useAuthStore().user = user
    api.get.mockRejectedValue(new Error('offline'))
    const wrapper = await render(ProfileView)
    await flushPromises()
    expect(wrapper.get('[role="alert"]').exists()).toBe(true)
    expect(wrapper.find('form').exists()).toBe(false)
    wrapper.unmount()
  })
})
