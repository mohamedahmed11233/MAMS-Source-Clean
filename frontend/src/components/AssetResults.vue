<script setup>
import SearchHighlight from './SearchHighlight.vue'
defineProps({ assets: { type: Array, default: () => [] }, view: { type: String, default: 'grid' }, query: { type: String, default: '' } })
const types = { image: 'صورة', video: 'فيديو', audio: 'صوت', project_file: 'ملف إنتاج' }
const size = value => value == null ? '—' : `${(value / 1024 / 1024).toLocaleString('ar', { maximumFractionDigits: 1 })} MB`
</script>
<template>
  <ul :class="view === 'grid' ? 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3' : 'space-y-3'" aria-label="الأصول الإعلامية">
    <li v-for="asset in assets" :key="asset.id" class="overflow-hidden rounded-xl border border-slate-700 bg-slate-900">
      <RouterLink :to="`/assets/${asset.id}`" :class="['block h-full', view === 'list' ? 'flex items-center gap-4 p-3' : 'p-4']">
        <div :class="['flex items-center justify-center rounded-lg bg-slate-950 text-slate-400', view === 'list' ? 'h-20 w-24 shrink-0' : 'mb-4 h-40']">
          <img v-if="asset.thumbnail_url" :src="asset.thumbnail_url" :alt="asset.original_filename" loading="lazy" class="h-full w-full object-contain" @error="$event.target.style.visibility = 'hidden'" />
          <span v-else>{{ types[asset.media_type] }}</span>
        </div>
        <div class="min-w-0"><h2 class="break-words font-semibold" dir="auto"><SearchHighlight :text="asset.original_filename" :query="query" /></h2>
          <p class="mt-2 text-sm text-slate-400">{{ types[asset.media_type] }} · <span dir="ltr">{{ size(asset.size_bytes) }}</span></p>
          <p class="mt-1 text-sm text-slate-400" dir="auto"><SearchHighlight :text="asset.uploader?.username || ''" :query="query" /></p>
          <p v-if="query && asset.notes" class="mt-2 text-sm text-slate-300" dir="auto"><SearchHighlight :text="asset.notes.slice(0, 160)" :query="query" />{{ asset.notes.length > 160 ? '…' : '' }}</p>
          <p v-if="asset.category_labels?.length" class="mt-2 text-xs text-slate-300"><span v-for="category in asset.category_labels" :key="category.id" class="me-2"><SearchHighlight :text="category.name" :query="query" /></span></p>
          <p v-if="asset.tag_labels?.length" class="mt-2 text-xs text-cyan-300"><span v-for="tag in asset.tag_labels" :key="tag.id" class="me-2"><SearchHighlight :text="tag.name" :query="query" /></span></p>
        </div>
      </RouterLink>
    </li>
  </ul>
</template>
