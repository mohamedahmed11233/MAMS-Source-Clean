<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../services/api'
import { workflowError } from '../services/workflow'
import AssetPicker from './AssetPicker.vue'
import AppIcon from './AppIcon.vue'
import MediaUpload from './MediaUpload.vue'
const props = defineProps({
  projectId: Number, occurrenceId: Number, canEdit: Boolean,
  contextLabel: String, requiredSensitive: Boolean,
})
const emit = defineEmits(['assets-loaded'])
const assets = ref([]), ids = ref([]), selected = ref([]), failed = ref({}), loading = ref(false), busy = ref(false), error = ref(''), message = ref(''), picker = ref(false), page = ref(1)
const uploaderOpened = ref(false)
const targetCanEdit = ref(false)
const canManageMedia = computed(() => props.canEdit && targetCanEdit.value)
const target = computed(() => props.occurrenceId ? `occurrences/${props.occurrenceId}/` : `projects/${props.projectId}/`)
// Inline paths keep every supported file type readable with the existing subset font.
const icons = { image: 'M4 5h16v14H4z M8 9h.01 M4 16l5-5 4 4 3-3 4 4', video: 'M5 4h14v16H5z M10 8l6 4-6 4z', audio: 'M9 18V5l10-2v13 M9 5l10-2 M9 15c-5-2-7 4-3 5 2 0 3-1 3-3 M19 13c-5-2-7 4-3 5 2 0 3-1 3-3', project_file: 'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6' }
let sequence = 0
async function load(number = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; assets.value = []
  let targetVerified = false
  try {
    const { data } = await api.get(target.value)
    if (current !== sequence) return
    targetVerified = true
    targetCanEdit.value = data.can_edit_assets === true
    const linked = data.assets || [], lastPage = Math.max(1, Math.ceil(linked.length / 8)), requested = Math.min(number, lastPage)
    emit('assets-loaded', linked)
    const records = await Promise.all(linked.slice((requested - 1) * 8, requested * 8).map(id => api.get(`assets/${id}/`)))
    if (current === sequence) { ids.value = linked; assets.value = records.map(item => item.data); page.value = requested; failed.value = {} }
  } catch (failure) {
    if (current === sequence) {
      if (!targetVerified) targetCanEdit.value = false
      error.value = workflowError(failure)
    }
  }
  finally { if (current === sequence) loading.value = false }
}
async function update(removeId) {
  if (busy.value || !canManageMedia.value) return
  const current = sequence, endpoint = target.value
  busy.value = true; error.value = ''; message.value = ''
  try {
    if (removeId) {
      await api.delete(`${endpoint}asset-links/${removeId}/`)
    } else {
      const idsToLink = [...new Set(selected.value.map(asset => asset.id))]
      for (let offset = 0; offset < idsToLink.length; offset += 100) {
        if (current !== sequence || !canManageMedia.value) return
        await api.post(`${endpoint}link-assets/`, { asset_ids: idsToLink.slice(offset, offset + 100) })
      }
    }
    if (current === sequence) { selected.value = []; picker.value = false; message.value = removeId ? 'تم إلغاء الربط. الملف الأصلي محفوظ في المكتبة.' : 'تم ربط الملفات.'; await load(page.value) }
  } catch (failure) { if (current === sequence) error.value = workflowError(failure) }
  finally { busy.value = false }
}
watch(canManageMedia, allowed => {
  if (!allowed) { picker.value = false; selected.value = []; uploaderOpened.value = false }
})
watch(target, () => { targetCanEdit.value = false; uploaderOpened.value = false; picker.value = false; selected.value = []; message.value = ''; load() }, { immediate: true })
onBeforeUnmount(() => sequence++)
</script>
<template>
  <section aria-label="وسائط المشروع">
    <div class="project-toolbar"><p class="project-muted">الملفات المرتبطة مباشرة {{ occurrenceId ? 'بالمجلد المحدد' : 'بالمشروع' }}<span v-if="!loading && !error"> · {{ ids.length }}</span></p><button v-if="canManageMedia" class="mams-button mams-button-primary" :disabled="busy" :aria-expanded="picker" @click="picker = !picker">ربط ملفات</button></div>
    <details v-if="canManageMedia" :key="target" class="project-card project-context-upload" @toggle="uploaderOpened ||= $event.target.open">
      <summary>{{ occurrenceId ? 'رفع ملفات لهذا المجلد' : 'رفع ملفات لهذا المشروع' }}</summary>
      <MediaUpload
        v-if="uploaderOpened"
        :project-id="projectId"
        :occurrence-id="occurrenceId"
        :context-label="contextLabel"
        :required-sensitive="requiredSensitive"
        @links-updated="load()"
      />
    </details>
    <div v-if="picker && canManageMedia" class="project-card project-form"><AssetPicker v-model="selected" multiple label="اختيار الملفات" /><div class="project-actions"><button class="mams-button mams-button-primary" :disabled="busy || !selected.length" @click="update()">حفظ الربط</button><button class="mams-button" :disabled="busy" @click="picker = false">إلغاء</button></div></div>
    <p v-if="message" role="status" class="project-feedback">{{ message }}</p>
    <p v-if="error" role="alert" class="project-error">{{ error }} <button class="mams-button" :disabled="busy" @click="load(page)">إعادة المحاولة</button></p>
    <div v-if="loading" class="project-card project-state" role="status">جارٍ تحميل الوسائط…</div>
    <template v-else-if="!error">
      <div v-if="!assets.length" class="project-card project-state"><AppIcon name="video_library" /><h2>لا توجد ملفات مرتبطة</h2><p class="project-muted">{{ canManageMedia ? 'استخدم «ربط ملفات» لاختيار ملفات من المكتبة.' : 'لم تُربط ملفات بهذا النطاق بعد.' }}</p></div>
      <ul v-else class="project-media-grid"><li v-for="asset in assets" :key="asset.id" class="project-media-card"><RouterLink :to="`/assets/${asset.id}`"><div class="project-media-thumbnail"><img v-if="asset.thumbnail_url && !failed[asset.id]" :src="asset.thumbnail_url" alt="" loading="lazy" @error="failed[asset.id] = true" /><div v-else class="project-media-fallback"><svg class="mams-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path :d="icons[asset.media_type] || icons.project_file" /></svg><span>المعاينة غير متاحة</span></div></div><div class="project-media-caption"><svg class="mams-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path :d="icons[asset.media_type] || icons.project_file" /></svg><span :title="asset.original_filename" dir="auto">{{ asset.original_filename }}</span></div></RouterLink><button v-if="canManageMedia" class="project-unlink" :disabled="busy" :aria-label="`إلغاء الربط: ${asset.original_filename}`" @click="update(asset.id)">إلغاء الربط</button></li></ul>
      <nav v-if="ids.length > 8" class="project-pagination" aria-label="صفحات الوسائط"><span>{{ page }} / {{ Math.ceil(ids.length / 8) }}</span><button class="mams-button" :disabled="busy || page <= 1" @click="load(page - 1)">السابق</button><button class="mams-button" :disabled="busy || page * 8 >= ids.length" @click="load(page + 1)">التالي</button></nav>
    </template>
  </section>
</template>
