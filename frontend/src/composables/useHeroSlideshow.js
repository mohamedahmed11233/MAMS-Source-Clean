import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

export const slideDuration = 6000
const effects = [
  ['inset(0 0 0 100%)', 'inset(0)'],
  ['circle(0% at 70% 50%)', 'circle(150% at 70% 50%)'],
  ['inset(100% 0 0 0)', 'inset(0)'],
  ['inset(0 100% 0 0)', 'inset(0)'],
]

export function useHeroSlideshow(assets, stage) {
  const layers = ref([]), reduced = ref(false), hidden = ref(false)
  const failed = ref(new Set())
  const slides = computed(() => assets.value.slice(0, 8).filter(asset => !failed.value.has(asset.id)))
  const active = computed(() => layers.value.at(-1))
  const index = computed(() => slides.value.findIndex(asset => asset.id === active.value?.asset.id))
  const moving = computed(() => !reduced.value && slides.value.length > 1)
  let timer, retirement, query, generation = 0, serial = 0, effectIndex = 0
  let startedAt = 0, remaining = slideDuration, waiting = false
  let controller = new AbortController()
  const cache = new Map()

  function preload(url, signal) {
    if (cache.has(url)) return cache.get(url)
    const ready = new Promise(resolve => {
      const image = new Image()
      const timeout = setTimeout(() => finish(false), 5000)
      const abort = () => finish(false)
      function finish(success) {
        clearTimeout(timeout)
        signal.removeEventListener('abort', abort)
        image.onload = image.onerror = null
        if (!success) image.removeAttribute('src')
        resolve(success)
      }
      image.onload = () => finish(true)
      image.onerror = () => finish(false)
      signal.addEventListener('abort', abort, { once: true })
      image.src = url
    })
    cache.set(url, ready)
    return ready
  }

  async function prepare(asset, signal) {
    const urls = asset.media_type === 'image'
      ? [asset.preview_url, asset.thumbnail_url] : [asset.thumbnail_url]
    const candidates = [...new Set(urls.filter(Boolean))]
    if (!candidates.length) return { asset, src: null }
    for (const url of candidates) {
      if (signal.aborted) return null
      if (await preload(url, signal)) return { asset, src: url }
    }
    return null
  }

  function following() { return slides.value[(index.value + 1) % slides.value.length] }

  function schedule() {
    clearTimeout(timer)
    if (hidden.value || !moving.value || !active.value || waiting) return
    startedAt = performance.now()
    timer = setTimeout(() => { timer = undefined; remaining = 0; advance(following()) }, remaining)
  }

  async function advance(candidate, first = false) {
    if (!candidate) return
    const run = generation
    waiting = true
    let selected = null
    while (candidate) {
      selected = await prepare(candidate, controller.signal)
      if (run !== generation) return
      if (selected) break
      failed.value = new Set([...failed.value, candidate.id])
      candidate = first ? slides.value[0] : following()
      if (candidate?.id === active.value?.asset.id) candidate = null
    }
    waiting = false
    if (!selected && first && assets.value.length) selected = { asset: assets.value[0], src: null }
    if (!selected || (!first && hidden.value)) return
    const animate = moving.value
    const [from, to] = animate ? effects[effectIndex++ % effects.length] : ['inset(0)', 'inset(0)']
    const id = ++serial
    const layer = { ...selected, id, clip: from, animate }
    clearTimeout(retirement)
    layers.value = [...(animate ? layers.value.slice(-1) : []), layer]
    await nextTick()
    if (run !== generation) return
    if (animate) {
      // Commit the clipped frame before setting the transition target.
      const node = stage.value?.lastElementChild
      if (node) void node.offsetWidth
      active.value.clip = to
      retirement = setTimeout(() => { layers.value = layers.value.slice(-1) }, 1700)
    }
    remaining = slideDuration
    schedule()
    const upcoming = following()
    if (moving.value && upcoming && upcoming.id !== selected.asset.id) void prepare(upcoming, controller.signal)
  }

  function reset() {
    generation++
    clearTimeout(timer)
    timer = undefined
    clearTimeout(retirement)
    controller.abort()
    controller = new AbortController()
    cache.clear()
    failed.value = new Set()
    layers.value = []
    waiting = false
    effectIndex = 0
    remaining = slideDuration
    advance(slides.value[0], true)
  }

  function visibility() {
    hidden.value = document.hidden
    if (!hidden.value) { schedule(); return }
    if (timer !== undefined) remaining = Math.max(0, remaining - (performance.now() - startedAt))
    clearTimeout(timer)
    timer = undefined
  }

  function preference() { reduced.value = Boolean(query?.matches); reset() }
  watch(assets, reset)
  onMounted(() => {
    query = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    query?.addEventListener('change', preference)
    document.addEventListener('visibilitychange', visibility)
    visibility()
    preference()
  })
  onBeforeUnmount(() => {
    generation++
    clearTimeout(timer)
    clearTimeout(retirement)
    controller.abort()
    query?.removeEventListener('change', preference)
    document.removeEventListener('visibilitychange', visibility)
  })
  return { active, hidden, index, layers, moving, slides }
}
