<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import { failedMedia, mediaIcons, mediaSize, mediaTypes, pendingMedia } from '../services/folderPage'
import { dateLabel } from '../services/workflow'

const props = defineProps({
  asset: { type: Object, required: true }, index: Number, count: Number,
  neighbors: { type: Array, default: () => [] }, canEdit: Boolean, busy: Boolean, issue: String,
})
const emit = defineEmits(['close', 'move', 'unlink'])
const dialog = ref(null), closeButton = ref(null), broken = ref(false)
onMounted(async () => {
  if (dialog.value.showModal) dialog.value.showModal()
  else dialog.value.setAttribute('open', '')
  await nextTick()
  closeButton.value?.focus()
})
watch(() => props.asset.id, () => { broken.value = false })
function keys(event) {
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    if (event.target?.tagName === 'VIDEO') return
    event.preventDefault()
    if (!props.busy) emit('move', event.key === 'ArrowLeft' ? 1 : -1)
  } else if (event.key === 'Escape') {
    event.preventDefault(); emit('close')
  } else if (event.key === 'Tab') {
    const focusable = [...dialog.value.querySelectorAll('a[href], button:not(:disabled), video[controls]')]
    if (focusable.length && event.shiftKey && document.activeElement === focusable[0]) {
      event.preventDefault(); focusable.at(-1).focus()
    } else if (focusable.length && !event.shiftKey && document.activeElement === focusable.at(-1)) {
      event.preventDefault(); focusable[0].focus()
    }
  }
}
</script>

<template>
  <dialog ref="dialog" class="folder-viewer" aria-labelledby="folder-viewer-title" dir="rtl"
    @cancel.prevent="emit('close')" @keydown="keys">
    <div class="folder-viewer-layout">
      <section class="folder-viewer-media">
        <header>
          <button ref="closeButton" type="button" class="folder-viewer-button" aria-label="إغلاق المعاينة" @click="emit('close')">×</button>
          <strong dir="auto">{{ asset.original_filename }}</strong><small dir="ltr">{{ index + 1 }} / {{ count }}</small>
        </header>
        <div class="folder-viewer-stage" :aria-busy="busy">
          <button type="button" class="folder-viewer-button folder-viewer-prev" aria-label="الملف السابق" :disabled="busy || index <= 0" @click="emit('move', -1)">›</button>
          <Transition name="folder-preview">
            <img v-if="!broken && asset.preview_url && asset.media_type === 'image'" :key="asset.id" :src="asset.preview_url" :alt="asset.original_filename" @error="broken = true" />
            <video v-else-if="!broken && asset.preview_url && asset.media_type === 'video'" :key="asset.id" :src="asset.preview_url" :poster="asset.thumbnail_url || undefined" controls playsinline preload="metadata" @error="broken = true" />
            <div v-else :key="`empty-${asset.id}`" class="folder-viewer-fallback">
              <AppIcon :name="mediaIcons[asset.media_type] || 'description'" />
              <span>{{ pendingMedia(asset) ? 'جاري تجهيز المعاينة' : failedMedia(asset) ? 'تعذرت المعالجة' : 'المعاينة غير متاحة' }}</span>
            </div>
          </Transition>
          <button type="button" class="folder-viewer-button folder-viewer-next" aria-label="الملف التالي" :disabled="busy || index >= count - 1" @click="emit('move', 1)">‹</button>
        </div>
        <p v-if="issue" class="folder-viewer-issue" role="alert">{{ issue }}</p>
        <template v-for="neighbor in neighbors" :key="neighbor.id">
          <img v-if="neighbor.media_type === 'image' && neighbor.preview_url" hidden :src="neighbor.preview_url" alt="" />
        </template>
      </section>
      <aside class="folder-viewer-info">
        <h2 id="folder-viewer-title" dir="auto">{{ asset.original_filename }}</h2>
        <dl>
          <dt>النوع</dt><dd>{{ mediaTypes[asset.media_type] || '—' }}</dd>
          <dt>الحجم</dt><dd>{{ mediaSize(asset.size_bytes) }}</dd>
          <dt>تاريخ الرفع</dt><dd>{{ dateLabel(asset.uploaded_at) }}</dd>
          <dt>رفع بواسطة</dt><dd dir="auto">{{ asset.uploader?.username || '—' }}</dd>
          <dt>الوسوم</dt><dd>{{ (asset.tag_labels || []).map(item => item.name).join('، ') || '—' }}</dd>
          <dt>التصنيفات</dt><dd>{{ (asset.category_labels || []).map(item => item.name).join('، ') || '—' }}</dd>
        </dl>
        <RouterLink :to="`/assets/${asset.id}`" class="mams-button mams-button-primary">فتح صفحة الملف</RouterLink>
        <a v-if="asset.download_url" :href="asset.download_url" class="mams-button">تنزيل</a>
        <button v-if="canEdit" type="button" class="mams-button folder-danger" @click="emit('unlink', asset)">إلغاء الربط عن المجلد</button>
      </aside>
    </div>
  </dialog>
</template>
