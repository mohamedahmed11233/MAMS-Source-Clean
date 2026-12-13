<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import UploadTaxonomy from './UploadTaxonomy.vue'
import '../upload.css'
const props = defineProps({ asset: { type: Object, required: true } })
const emit = defineEmits(['close', 'saved'])
const auth = useAuthStore(), form = ref(null), notesInput = ref(null), busy = ref(false), error = ref('')
function localTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
const originalTime = localTime(props.asset.capture_date)
const notes = ref(props.asset.notes || ''), capture = ref(originalTime), sensitive = ref(props.asset.is_sensitive)
const tags = ref([...(props.asset.tag_labels || [])]), categories = ref([...(props.asset.category_labels || [])])
const previousOverflow = document.body.style.overflow
function close() { if (!busy.value) emit('close') }
function trap(event) {
  const items = [...form.value.querySelectorAll('input:not([disabled]), textarea:not([disabled]), button:not([disabled]), select:not([disabled])')]
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0]?.focus() }
}
async function save() {
  if (busy.value) return
  error.value = ''
  const payload = { notes: notes.value, tag_ids: tags.value.map(item => item.id), category_ids: categories.value.map(item => item.id) }
  // Preserve original seconds/timezone when the capture field has not changed.
  if (capture.value !== originalTime) {
    const date = capture.value ? new Date(capture.value) : null
    if (date && !Number.isFinite(date.getTime())) { error.value = 'أدخل تاريخ التقاط صحيحًا.'; return }
    payload.capture_date = date ? date.toISOString() : null
  }
  if (auth.isAdministrator && sensitive.value !== props.asset.is_sensitive) payload.is_sensitive = sensitive.value
  busy.value = true
  try { await api.patch(`assets/${props.asset.id}/`, payload); emit('saved', props.asset.id) }
  catch (failure) {
    error.value = [403, 404].includes(failure.response?.status) ? 'الملف غير متاح للتعديل لحسابك. تحقق من الصلاحيات.' : failure.response?.status === 400 ? 'تعذر حفظ البيانات. تحقق من التاريخ والتصنيفات والوسوم المختارة.' : 'تعذر حفظ التعديل. حاول مجددًا.'
  } finally { busy.value = false }
}
onMounted(async () => { document.body.style.overflow = 'hidden'; await nextTick(); notesInput.value?.focus() })
onBeforeUnmount(() => { document.body.style.overflow = previousOverflow })
</script>
<template>
  <div class="asset-editor-backdrop" @click.self="close">
    <form ref="form" class="asset-editor" role="dialog" aria-modal="true" aria-labelledby="asset-edit-heading" @submit.prevent="save" @keydown.esc.prevent="close" @keydown.tab="trap">
      <h2 id="asset-edit-heading">تعديل بيانات الملف</h2><p class="asset-muted" dir="auto">{{ asset.original_filename }}</p>
      <label>الملاحظات<textarea ref="notesInput" v-model="notes" :disabled="busy" rows="4" class="asset-input" /></label>
      <label>تاريخ الالتقاط<input v-model="capture" :disabled="busy" type="datetime-local" class="asset-input" /><small class="asset-muted">التاريخ والوقت بتوقيت جهازك. اتركه فارغًا لإزالته.</small></label>
      <UploadTaxonomy v-model="categories" kind="categories" label="التصنيفات" :disabled="busy" />
      <UploadTaxonomy v-model="tags" kind="tags" label="الوسوم" :disabled="busy" />
      <label v-if="auth.isAdministrator" class="asset-sensitive-input"><input v-model="sensitive" type="checkbox" :disabled="busy" />محتوى حساس</label>
      <p v-if="error" role="alert" class="asset-inline-error">{{ error }}</p>
      <div class="asset-editor-actions"><button class="mams-button mams-button-primary" :disabled="busy" type="submit">{{ busy ? 'جارٍ الحفظ…' : 'حفظ التعديلات' }}</button><button class="mams-button" :disabled="busy" type="button" @click="close">إلغاء</button></div>
    </form>
  </div>
</template>
