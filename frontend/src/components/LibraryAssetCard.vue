<script setup>
import { ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import SearchHighlight from './SearchHighlight.vue'
const props = defineProps({ asset: { type: Object, required: true }, query: { type: String, default: '' }, list: Boolean, rich: Boolean })
const failed = ref(false)
watch(() => [props.asset.id, props.asset.thumbnail_url], () => { failed.value = false })
const types = { image: 'صورة', video: 'فيديو', audio: 'صوت', project_file: 'ملف مشروع' }
const icons = { image: 'photo_camera', video: 'play_arrow', audio: 'graphic_eq', project_file: 'description' }
const processing = { pending: 'في انتظار المعالجة', processing: 'جارٍ المعالجة', failed: 'فشلت المعالجة', queue_failed: 'تعذر بدء المعالجة', no_file: 'الملف غير مرفق' }
const typePaths = { image: 'M3 4h18v16H3z M7 8h.01 M3 17l6-6 5 5 3-3 4 4', video: 'M4 4h16v16H4z M10 8l6 4-6 4z', audio: 'M4 9v6 M8 4v16 M12 7v10 M16 3v18 M20 8v8', project_file: 'M6 2h8l4 4v16H6z M14 2v5h4 M9 12h6 M9 16h6' }
function duration(value) { if (value == null || !Number.isFinite(Number(value))) return ''; const seconds = Math.floor(Number(value)); return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}` }
function date(value) { return value && Number.isFinite(new Date(value).getTime()) ? new Date(value).toLocaleDateString('ar-EG') : '' }
function size(value) {
  if (value == null) return 'الحجم غير متاح'
  const unit = value >= 1024 ** 3 ? 3 : value >= 1024 ** 2 ? 2 : value >= 1024 ? 1 : 0
  return `${(value / 1024 ** unit).toLocaleString('ar-EG', { maximumFractionDigits: 1 })} ${['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت'][unit]}`
}
</script>

<template>
  <li class="library-asset" :class="{ 'is-list': list, 'is-rich': rich }">
    <RouterLink :to="`/assets/${asset.id}`" class="library-asset-link" :aria-label="asset.original_filename">
      <div class="library-thumbnail">
        <img v-if="asset.thumbnail_url && !failed" :src="asset.thumbnail_url" alt="" loading="lazy" @error="failed = true" />
        <div v-else class="library-thumbnail-fallback" :class="{ 'is-audio': rich && asset.media_type === 'audio', 'is-project-file': rich && asset.media_type === 'project_file' }"><svg v-if="rich" class="search-media-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path :d="typePaths[asset.media_type] || typePaths.project_file" /></svg><AppIcon v-else :name="icons[asset.media_type] || 'description'" /><span>{{ rich && processing[asset.processing_status] ? processing[asset.processing_status] : rich && ['audio', 'project_file'].includes(asset.media_type) ? types[asset.media_type] : 'المعاينة غير متاحة' }}</span></div>
        <span v-if="asset.media_type === 'video' && asset.preview_url && !failed" class="library-video-indicator" aria-label="معاينة فيديو متاحة"><AppIcon name="play_arrow" /></span>
        <span v-if="asset.is_sensitive" class="library-sensitive"><AppIcon name="lock" />مقيّد</span>
        <span v-if="rich" class="search-type-badge">{{ types[asset.media_type] || 'ملف' }}</span>
        <div v-if="rich && (asset.width && asset.height || asset.duration_seconds != null)" class="search-media-facts" dir="ltr"><span v-if="asset.width && asset.height">{{ asset.width }} × {{ asset.height }}</span><span v-if="asset.duration_seconds != null">{{ duration(asset.duration_seconds) }}</span></div>
      </div>
      <div class="library-asset-copy">
        <h2 :title="asset.original_filename" dir="auto"><SearchHighlight :text="asset.original_filename" :query="query" /></h2>
        <p v-if="rich && asset.notes" class="search-asset-notes" :title="asset.notes" dir="auto"><SearchHighlight :text="asset.notes" :query="query" /></p>
        <div class="library-asset-meta"><span><AppIcon :name="icons[asset.media_type] || 'description'" />{{ types[asset.media_type] || 'ملف' }}</span><span>{{ size(asset.size_bytes) }}</span></div>
        <div v-if="rich" class="search-asset-context"><span v-if="asset.uploader?.username" :title="`الرافع: ${asset.uploader.username}`" dir="auto">{{ asset.uploader.username }}</span><time v-if="asset.uploaded_at || asset.created_at" :datetime="asset.uploaded_at || asset.created_at" :title="asset.uploaded_at ? 'تاريخ الرفع' : 'تاريخ التسجيل'">{{ date(asset.uploaded_at || asset.created_at) }}</time></div>
      </div>
      <span class="library-filename-tooltip" dir="auto" aria-hidden="true">{{ asset.original_filename }}</span>
    </RouterLink>
  </li>
</template>
