import { describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../App.vue'
import ServiceStatus from '../components/ServiceStatus.vue'
import { routes } from '../router'
import { api } from '../services/api'
vi.mock('../services/api', () => ({ api: { get: vi.fn() }, setCsrfToken: vi.fn() }))

describe('Arabic foundation interface', () => {
  it.each([['ok', 'متصل'], ['unavailable', 'غير متاح'], [null, 'لم يُفحص بعد']])('renders %s accurately', (status, label) => {
    expect(mount(ServiceStatus, { props: { name: 'PostgreSQL', status } }).text()).toContain(label)
  })
  it('loads the routed RTL shell and refreshes live health', async () => {
    api.get.mockResolvedValue({ data: { status: 'ok', checks: { database: 'ok', redis: 'ok' } } })
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/system-status')
    await router.isReady()
    const wrapper = mount(App, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.attributes('dir')).toBe('rtl')
    expect(wrapper.attributes('lang')).toBe('ar')
    expect(wrapper.find('h1').text()).toBe('حالة النظام')
    expect(wrapper.text()).toContain('PostgreSQL')
    expect(wrapper.text()).toContain('متصل')
    api.get.mockClear()
    await wrapper.find('button').trigger('click')
    await flushPromises()
    expect(api.get.mock.calls.map(([endpoint]) => endpoint)).toEqual(['health/live/', 'health/ready/'])
    wrapper.unmount()
  })
  it('shows connection errors and retry control', async () => {
    api.get.mockRejectedValue(new Error('offline'))
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/system-status')
    const wrapper = mount(App, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.find('[role="alert"]').text()).toContain('تعذر الاتصال')
    expect(wrapper.find('button').exists()).toBe(true)
    wrapper.unmount()
  })
  it('routes unknown pages to an Arabic not-found view', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    await router.push('/missing')
    const wrapper = mount(App, { global: { plugins: [createPinia(), router] } })
    await flushPromises()
    expect(wrapper.find('h1').text()).toBe('الصفحة غير موجودة')
    wrapper.unmount()
  })
})
