<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../services/api'
import track from '../assets/login-scenes/track.svg'
import crew from '../assets/login-scenes/crew.svg'
import hall from '../assets/login-scenes/hall.svg'
import dunes from '../assets/login-scenes/dunes.svg'
import mountains from '../assets/login-scenes/mountains.svg'
import crane from '../assets/login-scenes/crane.svg'

const artwork = [track, crew, hall, dunes, mountains, crane]
const items = ref([])
const visible = ref(new Set())
const failed = ref(new Set())
const reduced = ref(false)
const pageHidden = ref(false)
const controller = new AbortController()
let observer, motion

function assetAt(column, row) {
  return items.value[(column * 3 + row % 6) % items.value.length]
}

const vObserveTile = {
  mounted(element) { observer?.observe(element) },
  unmounted(element) { observer?.unobserve(element) },
}

function visibilityChanged() { pageHidden.value = document.hidden }
function motionChanged(event) { reduced.value = event.matches }

onMounted(async () => {
  motion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
  if (motion) motionChanged(motion)
  visibilityChanged()
  motion?.addEventListener('change', motionChanged)
  document.addEventListener('visibilitychange', visibilityChanged)
  try {
    const { data } = await api.get('login-media/', { signal: controller.signal })
    items.value = Array.isArray(data.items) ? data.items : []
  } catch { /* The supplied illustrations remain visible when media is unavailable. */ }
})

if (typeof IntersectionObserver !== 'undefined') {
  observer = new IntersectionObserver(entries => {
    const next = new Set(visible.value)
    for (const entry of entries) {
      const key = entry.target.dataset.tile
      if (entry.isIntersecting) next.add(key)
      else next.delete(key)
    }
    visible.value = next
  })
}

onBeforeUnmount(() => {
  controller.abort()
  observer?.disconnect()
  motion?.removeEventListener('change', motionChanged)
  document.removeEventListener('visibilitychange', visibilityChanged)
})
</script>

<template>
  <div class="login-film" :class="{'login-film-paused': pageHidden || reduced}" aria-hidden="true">
    <div v-for="column in 6" :key="column" class="login-film-column">
      <div v-for="row in 12" :key="row" v-observe-tile class="login-film-tile"
           :data-tile="`${column}-${row}`">
        <img class="login-film-media" :src="artwork[((column - 1) * 3 + (row - 1) % 6) % artwork.length]" alt="" />
        <template v-for="asset in [assetAt(column - 1, row - 1)]" :key="asset?.id ?? 'empty'">
          <template v-if="asset && !failed.has(asset.id)">
            <video v-if="asset.media_type === 'video' && visible.has(`${column}-${row}`) && !pageHidden && !reduced"
                   class="login-film-media" :src="asset.src" muted playsinline autoplay loop
                   @loadeddata="$event.currentTarget.dataset.ready = 'true'"
                   @error="failed.add(asset.id)" />
            <img v-else-if="asset.media_type === 'image'" class="login-film-media" :src="asset.src"
                 loading="lazy" alt="" @error="failed.add(asset.id)" />
          </template>
        </template>
      </div>
    </div>
  </div>
</template>
