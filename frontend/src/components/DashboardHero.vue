<script setup>
import { computed, ref, toRef } from 'vue'
import AppIcon from './AppIcon.vue'
import { useHeroSlideshow } from '../composables/useHeroSlideshow'

const props = defineProps({
  assets: { type: Array, required: true }, greeting: String, name: String,
  hideMediaState: Boolean, loading: Boolean, error: String, canEdit: Boolean, canCustomize: Boolean, editorDisabled: Boolean,
})
defineEmits(['customize'])
const stage = ref(null)
const { active, hidden, index, layers, moving, slides } = useHeroSlideshow(toRef(props, 'assets'), stage)
const words = computed(() => [props.greeting, props.name].filter(Boolean).flatMap(text => text.trim().split(/\s+/)))
const date = new Intl.DateTimeFormat('ar-EG', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date())
const icons = { image: 'photo_camera', video: 'play_arrow', audio: 'graphic_eq', project_file: 'description' }
const duration = computed(() => {
  const value = active.value?.asset.duration_seconds
  if (active.value?.asset.media_type !== 'video' || value == null) return ''
  const seconds = Math.floor(Number(value))
  return `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}`
})
function pad(value) { return String(value).padStart(2, '0') }
</script>

<template>
  <section class="dash-hero dash-rise" :class="{ 'dash-paused': hidden }" :aria-busy="loading">
    <div ref="stage" class="dash-stage" aria-hidden="true">
      <div v-for="layer in layers" :key="layer.id" class="dash-layer" :class="{ 'is-moving': layer.animate }"
           :data-slide="layer.id" :style="{ clipPath: layer.clip }">
        <img v-if="layer.src" class="dash-hero-image" :src="layer.src" alt="" />
        <AppIcon v-else class="dash-hero-fallback" :name="icons[layer.asset.media_type] || 'description'" />
      </div>
    </div>
    <div class="dash-shade" aria-hidden="true" />
    <div class="dash-greeting">
      <p>{{ date }}</p>
      <h1 :key="active?.id ?? 0" :aria-label="words.join(' ')">
        <span v-for="(word, position) in words" :key="position" class="dash-word" dir="auto"
              :style="{ '--word-delay': `${position * 140}ms` }">{{ word }}</span>
      </h1>
      <div class="dash-actions">
        <RouterLink v-if="canEdit" class="dash-button dash-primary" to="/upload"><AppIcon name="cloud_upload" />رفع ملفات</RouterLink>
        <RouterLink v-if="canEdit" class="dash-button" to="/workflows"><AppIcon name="add" />مشروع جديد</RouterLink>
        <button v-if="canCustomize" type="button" class="dash-button" :disabled="editorDisabled" @click="$emit('customize')">تخصيص الداشبورد</button>
      </div>
      <p v-if="!hideMediaState && !assets.length" class="dash-hero-state">{{ loading ? 'جارٍ تحميل المواد…' : error ? 'تعذر عرض المواد' : 'لا توجد مواد بعد' }}</p>
    </div>
    <RouterLink v-if="active" :to="`/assets/${active.asset.id}`" class="dash-caption" :title="active.asset.original_filename">
      <AppIcon v-if="active.asset.media_type === 'video'" name="play_arrow" />
      <strong dir="auto">{{ active.asset.original_filename }}</strong>
      <span v-if="active.asset.is_sensitive" class="dash-restricted">مقيّد</span>
      <span v-if="duration" class="dash-count" dir="ltr">{{ duration }}</span>
      <span class="dash-count" dir="ltr">{{ pad(Math.max(index, 0) + 1) }} / {{ pad(slides.length || 1) }}</span>
    </RouterLink>
    <div v-if="slides.length && active" class="dash-segments" aria-hidden="true">
      <i v-for="(asset, position) in slides" :key="`${active.id}-${asset.id}`"
         :class="{ 'is-done': position < index || (!moving && position === index), 'is-active': moving && position === index }" />
    </div>
  </section>
</template>
