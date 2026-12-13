import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import DashboardHero from '../components/DashboardHero.vue'

const asset = (id, artwork = {}) => ({
  id, media_type: 'image', original_filename: `asset-${id}.png`, ...artwork,
})
let wrapper
const name = () => wrapper.get('.dash-caption strong').text()

async function render(assets, { reduced = false, hidden = false, failing = [] } = {}) {
  vi.useFakeTimers()
  const visible = vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden)
  const removeListener = vi.fn()
  vi.stubGlobal('matchMedia', () => ({ matches: reduced, addEventListener: vi.fn(), removeEventListener: removeListener }))
  const loads = []
  vi.stubGlobal('Image', class {
    set src(value) {
      loads.push(value)
      Promise.resolve().then(() => failing.includes(value) ? this.onerror?.() : this.onload?.())
    }
    removeAttribute() {}
  })
  wrapper = mount(DashboardHero, {
    props: { assets, greeting: 'مرحبًا بكم', name: 'editor' }, global: { stubs: { RouterLink: RouterLinkStub } },
  })
  await flushPromises()
  return { visible, loads, removeListener }
}
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('dashboard hero', () => {
  it('shows a calm empty state without a slide', async () => {
    await render([])
    expect(wrapper.text()).toContain('لا توجد مواد بعد')
    expect(wrapper.find('.dash-caption').exists()).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('keeps one restricted asset with null URLs static and uses a neutral icon', async () => {
    const { loads } = await render([asset(1, { is_sensitive: true })])
    await vi.advanceTimersByTimeAsync(18000)
    expect(name()).toBe('asset-1.png')
    expect(wrapper.get('.dash-hero-fallback').exists()).toBe(true)
    expect(wrapper.get('.dash-restricted').text()).toBe('مقيّد')
    expect(loads).toEqual([])
    expect(wrapper.find('.dash-segments .is-active').exists()).toBe(false)
  })

  it('uses an image preview then its thumbnail and skips failed posters', async () => {
    const { loads } = await render([
      asset(1, { preview_url: '/broken', thumbnail_url: '/thumbnail' }),
      asset(2, { media_type: 'video', thumbnail_url: '/broken-video', preview_url: '/video' }),
      asset(3),
    ], { failing: ['/broken', '/broken-video'] })
    expect(wrapper.get('img').attributes('src')).toBe('/thumbnail')
    expect(loads).toEqual(['/broken', '/thumbnail', '/broken-video'])
    await vi.advanceTimersByTimeAsync(6000)
    await flushPromises()
    expect(name()).toBe('asset-3.png')
    expect(wrapper.findAll('.dash-segments i')).toHaveLength(2)
  })

  it('keeps one active progress segment and restarts its timer on remount', async () => {
    const assets = [asset(1), asset(2)]
    const { removeListener } = await render(assets)
    const firstHeading = wrapper.get('h1').element
    await vi.advanceTimersByTimeAsync(6000)
    expect(name()).toBe('asset-2.png')
    expect(wrapper.get('h1').element).not.toBe(firstHeading)
    expect(wrapper.findAll('.dash-layer')).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(1700)
    expect(wrapper.findAll('.dash-layer')).toHaveLength(1)
    expect(wrapper.findAll('.dash-segments .is-active')).toHaveLength(1)
    wrapper.unmount()
    expect(removeListener).toHaveBeenCalledOnce()
    expect(vi.getTimerCount()).toBe(0)
    await render(assets)
    await vi.advanceTimersByTimeAsync(5999)
    expect(name()).toBe('asset-1.png')
    await vi.advanceTimersByTimeAsync(1)
    expect(name()).toBe('asset-2.png')
  })

  it('holds the remaining slide time while the tab is hidden', async () => {
    const { visible } = await render([asset(1), asset(2)])
    await vi.advanceTimersByTimeAsync(2000)
    visible.mockReturnValue(true)
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(12000)
    expect(name()).toBe('asset-1.png')
    expect(wrapper.classes()).toContain('dash-paused')
    visible.mockReturnValue(false)
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(3999)
    expect(name()).toBe('asset-1.png')
    await vi.advanceTimersByTimeAsync(1)
    expect(name()).toBe('asset-2.png')
  })

  it('respects reduced motion without removing the first item', async () => {
    await render([asset(1), asset(2)], { reduced: true })
    await vi.advanceTimersByTimeAsync(24000)
    expect(name()).toBe('asset-1.png')
    expect(wrapper.find('.is-moving').exists()).toBe(false)
    expect(wrapper.find('.dash-segments .is-active').exists()).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })
})
