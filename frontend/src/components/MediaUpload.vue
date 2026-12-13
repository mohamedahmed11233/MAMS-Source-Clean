<script setup>
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { api } from '../services/api'
import { sendFile, uploadError } from '../services/uploads'
import { droppedFiles, fileRejection, retryContextTransfer, runUploadPool, selectionKey } from '../services/contextUploads'
import { pendingMedia, useFolderPolling } from '../services/folderPage'
import { useAuthStore } from '../stores/auth'
import AppIcon from './AppIcon.vue'
import UploadTaxonomy from './UploadTaxonomy.vue'
import '../upload.css'

const auth = useAuthStore()
const props = defineProps({
  requiredSensitive: Boolean,
  standalone: Boolean,
  projectId: Number,
  occurrenceId: Number,
  contextLabel: String,
  dock: Boolean,
  initialMetadata: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['uploaded', 'links-updated'])
const items = reactive([])
const limits = ref(null), loading = ref(true), busy = ref(false), error = ref('')
const notes = ref(props.initialMetadata.notes || ''), sensitive = ref(false)
const effectiveSensitive = computed({ get: () => props.requiredSensitive || sensitive.value, set: value => { if (!props.requiredSensitive) sensitive.value = value } })
const captureDate = ref(''), tags = ref([...(props.initialMetadata.tags || [])]), categories = ref([...(props.initialMetadata.categories || [])])
const settingsOpen = ref(false), dragging = ref(false), skipped = ref(0)
const input = ref(null), selecting = ref(false), queuePage = ref(1), queueMode = ref('all')
const folderInput = ref(null), dockCollapsed = ref(false), dockDismissed = ref(false)
defineExpose({ chooseFiles: () => input.value?.click(), chooseFolder: () => folderInput.value?.click() })
const concurrency = ref(3)
const skipReasons = reactive({})
const previousBatch = ref(null), resumeOnly = ref(false)
const pendingBefore = computed(() => previousBatch.value?.files.filter(file => !file.done) || [])
let journalTimer
const linkEndpoint = computed(() => props.occurrenceId ? `occurrences/${props.occurrenceId}/link-assets/`
  : props.projectId ? `projects/${props.projectId}/link-assets/` : null)
const linked = computed(() => items.filter(item => item.linkState === 'linked'))
const linkedDuplicates = computed(() => linked.value.filter(item => item.duplicate).length)
const failedUploads = computed(() => items.filter(item => item.state === 'failed').length)
const failedLinks = computed(() => items.filter(item => item.linkState === 'failed').length)
const accepted = computed(() => limits.value ? Object.values(limits.value.formats).flat().join(',') : '')
const newUploads = computed(() => items.filter(item => item.state === 'complete' && !item.duplicate))
const duplicateCount = computed(() => items.filter(item => item.state === 'complete' && item.duplicate).length)
const totalBytes = computed(() => items.reduce((sum, item) => sum + item.file.size, 0))
const doneCount = computed(() => items.filter(item => ['complete', 'failed'].includes(item.state) && item.linkState !== 'linking').length)
const uploadedBytes = computed(() => items.reduce((sum, item) => sum + (
  item.state === 'complete' ? item.file.size
    : item.state === 'uploading' && item.progressKnown ? Math.round(item.file.size * (item.progress || 0) / 100) : 0
), 0))
const filteredItems = computed(() => queueMode.value === 'issues'
  ? items.filter(item => item.state === 'failed' || item.linkState === 'failed') : items)
const pageCount = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / 25)))
const visibleItems = computed(() => linkEndpoint.value
  ? filteredItems.value.slice((Math.min(queuePage.value, pageCount.value) - 1) * 25, Math.min(queuePage.value, pageCount.value) * 25) : items)
const canUpload = computed(() => ['administrator', 'editor'].includes(auth.user?.role))
const blockedSensitive = computed(() => props.requiredSensitive && !auth.isAdministrator)
let timer = null, disposed = false
const journalKey = computed(() => linkEndpoint.value && auth.user?.id
  ? `mams:upload:${auth.user.id}:${linkEndpoint.value}` : null)
let journalEnabled = false
const processingLabels = { pending: 'بانتظار المعالجة', processing: 'جارٍ معالجة الملف', ready: 'اكتملت معالجة الملف', failed: 'تعذرت المعالجة', queue_failed: 'خدمة المعالجة غير متاحة', no_file: 'لم يُرفق ملف' }
const dockPoll = useFolderPolling(
  () => props.dock && !dockCollapsed.value && !dockDismissed.value
    ? visibleItems.value.filter(item => pendingMedia(item.asset)).map(item => item.asset.id) : [],
  async (ids, isCurrent) => {
    const responses = await Promise.allSettled(ids.map(id => api.get(`assets/${id}/`)))
    if (!isCurrent()) return
    for (const response of responses) {
      if (response.status !== 'fulfilled') continue
      const asset = response.value.data
      for (const item of items) if (item.asset?.id === asset.id) item.asset = asset
    }
    if (responses.some(response => response.status === 'rejected')) throw new Error('Status refresh failed')
  },
  { maxRequests: 60, maxPerRound: 4 },
)

async function loadLimits() {
  loading.value = true; error.value = ''
  try {
    const { data } = await api.get('upload-limits/')
    if (disposed) return
    if (!data.formats || !Object.values(data.formats).every(value => Array.isArray(value)) ||
        !['max_file_bytes', 'max_direct_bytes', 'max_bulk_bytes', 'chunk_bytes', 'max_bulk_files'].every(key => Number.isSafeInteger(data[key]) && data[key] > 0)) throw new Error('Invalid upload configuration')
    limits.value = data
  }
  catch { if (!disposed) { limits.value = null; error.value = 'تعذر تحميل إعدادات الرفع. أعد المحاولة.' } }
  finally { loading.value = false }
}
function readJournal() {
  if (!journalKey.value || props.requiredSensitive) return
  try { previousBatch.value = JSON.parse(sessionStorage.getItem(journalKey.value)) }
  catch { previousBatch.value = null }
}
function saveJournal() {
  if (!journalEnabled || !journalKey.value) return
  try {
    const entries = new Map((previousBatch.value?.files || []).map(file => [file.key, file]))
    for (const item of items) {
      const key = selectionKey(item.file)
      entries.set(key, { key, name: item.file.name, done: item.linkState === 'linked' })
    }
    const files = [...entries.values()]
    if (files.some(file => !file.done)) sessionStorage.setItem(journalKey.value, JSON.stringify({ files }))
    else sessionStorage.removeItem(journalKey.value)
  } catch { /* The current batch remains usable with storage disabled or full. */ }
}
function scheduleJournal() {
  if (!journalEnabled || journalTimer || disposed) return
  journalTimer = setTimeout(() => { journalTimer = null; saveJournal() }, 250)
}
function recordSkip(reason, count = 1) {
  skipped.value += count
  skipReasons[reason] = (skipReasons[reason] || 0) + count
}
function addFiles(files, field = input.value) {
  if (busy.value || !limits.value) return
  error.value = ''
  dockDismissed.value = false
  dockCollapsed.value = false
  if (!linkEndpoint.value && items.length + files.length > limits.value.max_bulk_files) {
    error.value = `يمكن اختيار ${limits.value.max_bulk_files} ملفًا في الدفعة.`
    if (input.value) input.value.value = ''
    return
  }
  const messages = []
  const extensions = new Set(accepted.value.split(','))
  const pending = resumeOnly.value ? new Set(pendingBefore.value.map(file => file.key)) : null
  for (const file of files) {
    if (pending && !pending.has(selectionKey(file))) { recordSkip('خارج الملفات المتبقية'); continue }
    const reason = fileRejection(file, extensions, limits.value.max_file_bytes)
    if (reason) {
      if (linkEndpoint.value) recordSkip(reason)
      else messages.push(`${{ 'اسم غير صالح': 'اسم الملف غير صالح', 'نوع غير مدعوم': 'نوع الملف غير مفعّل' }[reason] || 'حجم الملف غير مسموح'}: ${file.name}`)
      continue
    }
    items.push({ id: crypto.randomUUID(), file, progress: 0, state: 'waiting', error: '', pollError: '', asset: null, sessionId: null, duplicate: false })
  }
  error.value = messages.join(' · ')
  if (field) field.value = ''
}
function metadataOptions() {
  let capture = null
  if (!linkEndpoint.value && captureDate.value) {
    const parsed = new Date(captureDate.value)
    if (!Number.isFinite(parsed.getTime())) throw new Error('تحقق من تاريخ ووقت الالتقاط.')
    capture = parsed.toISOString()
  }
  return { notes: notes.value, is_sensitive: props.requiredSensitive || (auth.isAdministrator && sensitive.value),
    ...(capture ? { capture_date: capture } : {}), tag_ids: tags.value.map(item => item.id), category_ids: categories.value.map(item => item.id) }
}
async function send(item, { endpoint = linkEndpoint.value, deferLink = false } = {}) {
  item.state = 'uploading'; item.error = ''; item.progress = 0; item.progressKnown = false
  try {
    if (blockedSensitive.value) throw new Error('اطلب من مدير النظام رفع الأصل المقيّد.')
    const options = metadataOptions()
    const transfer = () => sendFile(item, limits.value, options, value => { if (!disposed) item.progress = value })
    const result = await (endpoint ? retryContextTransfer(transfer, () => !disposed) : transfer())
    if (disposed && !endpoint) return
    if (!result.asset?.id) throw new Error('لم يتم تأكيد حفظ الأصل. أعد المحاولة للتحقق من النتيجة.')
    item.asset = result.asset; item.duplicate = result.duplicate; item.state = 'complete'
    if (!disposed) {
      emit('uploaded', result.asset)
      schedulePoll()
    }
    if (endpoint) {
      item.linkTarget = endpoint
      if (deferLink) { item.linkState = 'linking'; return true }
      return await linkAsset(item)
    }
  } catch (failure) {
    if (disposed) return
    item.state = 'failed'
    item.restartRequired = Boolean(failure.restartRequired)
    item.error = uploadError(failure)
  }
}
async function linkAssets(batch, endpoint) {
  if (!batch.length) return false
  for (const item of batch) { item.linkState = 'linking'; item.linkError = '' }
  let anyLinked = false
  try {
    const { data } = await api.post(endpoint, { asset_ids: [...new Set(batch.map(item => item.asset.id))] })
    const linkedIds = new Set(Array.isArray(data?.linked) ? data.linked : [])
    for (const item of batch) {
      if (linkedIds.has(item.asset.id)) { item.linkState = 'linked'; anyLinked = true }
      else { item.linkState = 'failed'; item.linkError = 'تعذر تأكيد الربط. أعد محاولة الربط.' }
    }
  } catch (failure) {
    const status = failure.response?.status
    const message = status === 403 || status === 404 ? 'لا تتوفر صلاحية الربط أو أن الوجهة غير متاحة.'
      : status === 400 ? 'الأصل غير متاح للربط بهذه الوجهة.'
        : 'تعذر تأكيد الربط. أعد محاولة الربط من دون رفع الملف مرة أخرى.'
    for (const item of batch) { item.linkState = 'failed'; item.linkError = message }
  }
  scheduleJournal()
  return anyLinked
}
const linkAsset = item => linkAssets([item], item.linkTarget)
async function uploadAll() {
  if (busy.value || selecting.value) return
  if (props.dock) dockPoll.restart()
  busy.value = true
  const endpoint = linkEndpoint.value
  let changed = false
  try {
    const waiting = items.filter(item => item.state === 'waiting')
    if (endpoint) {
      journalEnabled = !effectiveSensitive.value
      if (!resumeOnly.value) previousBatch.value = null
      saveJournal()
      const parallel = Number.isInteger(concurrency.value) ? Math.min(5, Math.max(1, concurrency.value)) : 3
      const windowSize = parallel * 4
      for (let start = 0; start < waiting.length && !disposed; start += windowSize) {
        const group = waiting.slice(start, start + windowSize)
        await runUploadPool(group, parallel, () => !disposed, item => send(item, { endpoint, deferLink: true }))
        if (await linkAssets(group.filter(item => item.linkState === 'linking'), endpoint)) changed = true
      }
    } else {
      for (const item of waiting) {
        if (disposed) break
        await send(item)
      }
    }
  } finally {
    if (!disposed) saveJournal()
    busy.value = false
    schedulePoll()
    if (changed && !disposed) emit('links-updated')
  }
}
async function retry(item) {
  if (busy.value) return
  busy.value = true
  try {
    if (linkEndpoint.value && item.restartRequired && item.sessionId) {
      try {
        await api.post(`uploads/${item.sessionId}/cancel/`)
        item.sessionId = null
      } catch (failure) {
        if (failure.response?.status === 404) item.sessionId = null
        else if (failure.response?.status !== 409) throw failure
        // A 409 means the session completed; sendFile will recover its saved asset.
      }
    }
    if (disposed) return
    if (await send(item) && !disposed) emit('links-updated')
  } catch (failure) { item.error = uploadError(failure) }
  finally { busy.value = false; schedulePoll() }
}
async function retryLink(item) {
  if (busy.value || item.linkState !== 'failed') return
  busy.value = true
  try {
    if (await linkAsset(item) && !disposed) emit('links-updated')
  } finally { busy.value = false }
}
async function retryProcessing(item) {
  if (item.processingRetry) return
  item.processingRetry = true; item.error = ''; item.pollError = ''
  try { const { data } = await api.post(`assets/${item.asset.id}/process/`); item.asset = data; schedulePoll() }
  catch { item.error = 'تعذر بدء المعالجة. تحقق من تشغيل خدمة المهام ثم حاول مجددًا.' }
  finally { item.processingRetry = false }
}
async function remove(item) {
  if (busy.value) return
  if (item.sessionId && item.state !== 'complete' && item.sessionState !== 'complete') {
    try { await api.post(`uploads/${item.sessionId}/cancel/`) }
    catch (failure) { if (failure.response?.status !== 404) { item.error = 'تعذر إلغاء الجلسة. أعد المحاولة.'; return } }
  }
  if (linkEndpoint.value && item.state === 'waiting') recordSkip('أُزيل من القائمة')
  items.splice(items.indexOf(item), 1)
}
async function refreshItem(item) {
  try { const { data } = await api.get(`assets/${item.asset.id}/`); if (!disposed) { item.asset = data; item.pollError = '' } }
  catch { if (!disposed) item.pollError = 'تعذر تحديث حالة المعالجة.' }
}
function schedulePoll() {
  if (props.dock || timer || disposed) return
  if (visibleItems.value.some(item => item.asset && !item.pollError && ['pending', 'processing'].includes(item.asset.processing_status))) {
    timer = setTimeout(async () => {
      timer = null
      for (const item of visibleItems.value.filter(item => item.asset && !item.pollError && ['pending', 'processing'].includes(item.asset.processing_status))) await refreshItem(item)
      schedulePoll()
    }, 3000)
  }
}
function formatBytes(value) {
  if (!value) return '0 بايت'
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), 3)
  return `${(value / 1024 ** index).toLocaleString('ar-EG', { maximumFractionDigits: 1 })} ${['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت'][index]}`
}
function iconFor(item) {
  const kind = Object.entries(limits.value?.formats || {}).find(([, extensions]) => extensions.includes('.' + item.file.name.split('.').at(-1).toLowerCase()))?.[0]
  return { video: 'movie_creation', image: 'image', audio: 'graphic_eq' }[kind] || 'description'
}
function statusLabel(item) { return item.state === 'waiting' ? 'جاهز للرفع' : item.state === 'uploading' ? (item.progress === 100 ? 'جارٍ تأكيد الحفظ' : 'جارٍ الرفع') : item.state === 'failed' ? 'تعذر الرفع' : item.duplicate ? 'ملف مكرر' : 'اكتمل الرفع' }
async function dropFiles(event) {
  dragging.value = false
  if (!linkEndpoint.value) { addFiles([...event.dataTransfer.files]); return }
  if (busy.value || selecting.value || !limits.value) return
  selecting.value = true
  try {
    const selection = await droppedFiles(event.dataTransfer)
    if (!disposed) {
      addFiles(selection.files)
      if (selection.unreadable) recordSkip('تعذر قراءة ملف أو مجلد', selection.unreadable)
    }
  } finally { selecting.value = false }
}
function changePage(value) { queuePage.value = value; schedulePoll() }
onMounted(() => {
  loadLimits()
  readJournal()
  if (linkEndpoint.value) window.addEventListener('pagehide', saveJournal)
})
onUnmounted(() => {
  saveJournal()
  disposed = true
  window.removeEventListener('pagehide', saveJournal)
  clearTimeout(timer)
  clearTimeout(journalTimer)
})
</script>

<template>
  <section v-if="props.standalone || linkEndpoint" class="mams-upload" dir="rtl" aria-labelledby="upload-title">
    <div class="upload-heading">
      <h2 v-if="linkEndpoint" id="upload-title">رفع وربط الملفات</h2>
      <h1 v-else id="upload-title">رفع الملفات</h1>
      <p v-if="linkEndpoint">الوجهة: <strong dir="auto">{{ contextLabel }}</strong> · {{ effectiveSensitive ? 'رفع مقيّد' : 'رفع عادي' }}</p>
      <p v-else>أضف ملفاتك إلى مكتبة الوسائط.</p>
      <p v-if="linkEndpoint">الملف المطابق في نفس نطاق الحساسية يُربط كأصل موجود، وتظل بياناته كما هي.</p>
    </div>
    <p v-if="loading" class="upload-message" role="status">جارٍ تحميل إعدادات الرفع…</p>
    <p v-if="error" class="upload-message upload-error" role="alert">{{ error }} <button v-if="!limits && !loading" type="button" class="upload-text-button" @click="loadLimits">إعادة المحاولة</button></p>
    <p v-if="blockedSensitive" class="upload-message upload-error">هذا المشروع مقيّد. اطلب من مدير النظام رفع الأصل المقيّد ثم منحك صلاحية استخدامه.</p>
    <p v-else-if="!canUpload" class="upload-message upload-error">رفع الملفات متاح للمحرر ومدير النظام فقط.</p>
    <template v-else-if="limits">
      <div class="upload-dropzone border-dashed" :class="{ 'is-dragging': dragging, 'is-busy': busy }" @dragover.prevent="dragging = !busy" @dragleave.prevent="dragging = false" @drop.prevent="dropFiles">
        <span class="upload-cloud"><AppIcon name="cloud_upload" /></span><h2>{{ linkEndpoint ? 'اسحب ملفات أو مجلدًا هنا' : 'اسحب الملفات وأفلتها هنا' }}</h2><p>أو اختر الملفات من جهازك</p>
        <div class="upload-picker-actions">
          <label class="mams-button mams-button-primary upload-select"><AppIcon name="add" />اختيار الملفات<input ref="input" type="file" multiple class="upload-file-input" aria-label="اختيار الملفات" :accept="linkEndpoint ? undefined : accepted" :disabled="busy || selecting" @change="addFiles([...$event.target.files], $event.target)" /></label>
          <label v-if="linkEndpoint" class="mams-button upload-select">اختيار مجلد<input ref="folderInput" type="file" multiple webkitdirectory class="upload-file-input" aria-label="اختيار مجلد" :disabled="busy || selecting" @change="addFiles([...$event.target.files], $event.target)" /></label>
        </div>
        <p v-if="selecting" role="status">جارٍ قراءة ملفات المجلد…</p>
        <p class="upload-formats" dir="auto">الصيغ المتاحة: {{ accepted.replaceAll(',', ' · ') }}</p>
        <p class="upload-limit">حتى {{ formatBytes(limits.max_file_bytes) }} للملف<span v-if="!linkEndpoint"> · حتى {{ limits.max_bulk_files }} ملفًا في القائمة</span></p>
      </div>
      <div class="upload-settings">
        <button class="upload-settings-toggle" type="button" :aria-expanded="settingsOpen" aria-controls="upload-metadata" @click="settingsOpen = !settingsOpen"><span class="upload-settings-icon"><AppIcon name="settings" /></span><span><strong>إعدادات الملفات <span>(اختياري — تُطبق على الملفات الجديدة)</span></strong><small>{{ linkEndpoint ? 'التصنيفات، الوسوم والملاحظات المشتركة' : 'تاريخ الالتقاط، التصنيفات، الوسوم والملاحظات المشتركة' }}</small></span><span class="upload-chevron" :class="{ expanded: settingsOpen }" aria-hidden="true" /></button>
        <div v-show="settingsOpen" id="upload-metadata" class="upload-metadata"><fieldset :disabled="busy"><div class="upload-settings-grid">
          <label v-if="!linkEndpoint" class="upload-field">تاريخ ووقت الالتقاط<input v-model="captureDate" type="datetime-local" :disabled="busy" /><small>بحسب توقيت جهازك؛ اتركه فارغًا لاستخراجه من الملف إن توفر.</small></label>
          <p v-else class="upload-file-meta">تاريخ الالتقاط يُقرأ من الملف إن توفر.</p>
          <label v-if="linkEndpoint" class="upload-field">الملفات التي تُرفع بالتوازي<select v-model.number="concurrency"><option v-for="count in 5" :key="count" :value="count">{{ count }}</option></select></label>
          <div class="upload-sensitive"><label v-if="auth.isAdministrator"><input v-model="effectiveSensitive" type="checkbox" :disabled="busy || props.requiredSensitive" />{{ props.requiredSensitive ? 'سيُرفع الملف كمحتوى مقيّد' : 'محتوى مقيّد يحتاج منح وصول صريح لغير المدير' }}</label></div>
          <UploadTaxonomy v-model="categories" kind="categories" label="التصنيفات" :disabled="busy" /><UploadTaxonomy v-model="tags" kind="tags" label="الوسوم" :disabled="busy" />
          <label class="upload-field upload-notes">ملاحظات وسياق الإنتاج<textarea v-model="notes" maxlength="10000" rows="2" :disabled="busy" placeholder="أضف ملاحظات مشتركة للملفات…" /></label>
        </div></fieldset></div>
      </div>
      <Teleport to="body" :disabled="!dock">
        <aside v-if="!dock || (!dockDismissed && (items.length || skipped || pendingBefore.length))"
          :class="{ 'folder-upload-dock': dock }" :dir="dock ? 'rtl' : undefined"
          :aria-label="dock ? 'متابعة رفع المجلد' : undefined">
          <header v-if="dock" class="folder-dock-heading">
            <strong>{{ busy ? 'جارٍ رفع الملفات' : 'متابعة رفع المجلد' }}</strong>
            <div>
              <button type="button" class="mams-button" :aria-expanded="!dockCollapsed" @click="dockCollapsed = !dockCollapsed">{{ dockCollapsed ? 'توسيع' : 'تصغير' }}</button>
              <button v-if="!busy" type="button" class="mams-button" aria-label="إغلاق لوحة الرفع" @click="dockDismissed = true">×</button>
            </div>
          </header>
          <progress v-if="dock && busy && items.length" class="folder-batch-progress" :value="doneCount" :max="items.length" :aria-label="'تقدم الدفعة'" />
          <p v-if="dock && dockCollapsed && items.length" class="upload-file-meta">{{ doneCount }} من {{ items.length }} ملف</p>
          <div v-show="!dock || !dockCollapsed" :class="{ 'folder-dock-body': dock }">
      <details v-if="linkEndpoint && pendingBefore.length" class="upload-resume">
        <summary>دفعة سابقة غير مكتملة · {{ pendingBefore.length }} ملفًا</summary>
        <p>اختَر نفس الملفات من جهازك. تقدر تقصر الاختيار على الملفات المتبقية من نفس المصدر.</p>
        <label><input v-model="resumeOnly" type="checkbox" :disabled="busy || selecting || !!items.length" /> اختيار الملفات المتبقية فقط من الدفعة السابقة</label>
        <pre dir="auto">{{ pendingBefore.map(file => file.name).join('\n') }}</pre>
      </details>
      <div class="upload-queue-heading"><h2>الملفات المحددة <span>{{ items.length }} ملفات</span></h2><span>إجمالي الحجم: <strong>{{ formatBytes(totalBytes) }}</strong></span></div>
      <div v-if="linkEndpoint && (items.length || skipped)" class="upload-summary upload-batch-summary">
        <div>
          <p role="status">{{ linked.length - linkedDuplicates }} ملفات جديدة اترفعت واتربطت · {{ linkedDuplicates }} أصول مطابقة اتربطت
            <small>{{ failedUploads }} فشل رفعها · {{ failedLinks }} لم تُربط بعد الحفظ أو العثور على مطابق · {{ skipped }} تم تخطيها</small>
          </p>
          <p v-if="items.length" class="upload-file-meta">انتهت محاولة {{ doneCount }} من {{ items.length }} · نقل مؤكد أو مقدّر من المتصفح: {{ formatBytes(uploadedBytes) }} / {{ formatBytes(totalBytes) }}</p>
          <p v-if="skipped" class="upload-file-meta">{{ Object.entries(skipReasons).map(([reason, count]) => `${count} ${reason}`).join(' · ') }}</p>
        </div>
        <button class="mams-button mams-button-primary" :disabled="busy || selecting || !items.some(item => item.state === 'waiting')" @click="uploadAll"><AppIcon name="cloud_upload" />{{ busy ? 'جارٍ الرفع…' : 'رفع الملفات المحددة' }}</button>
      </div>
      <nav v-if="linkEndpoint && (items.length > 25 || failedUploads || failedLinks)" class="upload-queue-nav" aria-label="صفحات قائمة الرفع">
        <label>عرض <select v-model="queueMode" @change="changePage(1)"><option value="all">كل الملفات</option><option value="issues">الملفات التي تحتاج إعادة محاولة</option></select></label>
        <span>{{ Math.min(queuePage, pageCount) }} / {{ pageCount }}</span>
        <button class="mams-button" :disabled="queuePage <= 1" @click="changePage(queuePage - 1)">السابق</button>
        <button class="mams-button" :disabled="queuePage >= pageCount" @click="changePage(queuePage + 1)">التالي</button>
      </nav>
      <p v-if="!items.length" class="upload-queue-empty">لم يتم اختيار ملفات بعد.</p>
      <p v-else-if="!visibleItems.length" class="upload-queue-empty">لا توجد ملفات تحتاج إعادة محاولة.</p>
      <ul v-else class="upload-queue" aria-label="قائمة الرفع"><li v-for="item in visibleItems" :key="item.id" class="upload-file-row" :class="{ 'has-failed': item.state === 'failed', 'is-duplicate': item.duplicate }">
        <span class="upload-file-icon"><img v-if="item.asset?.thumbnail_url" :src="item.asset.thumbnail_url" alt="معاينة الملف المرفوع" @error="$event.target.hidden = true" /><AppIcon v-else :name="iconFor(item)" /></span>
        <div class="upload-file-content"><div class="upload-file-heading"><strong dir="auto" :title="item.file.name">{{ item.file.name }}</strong><span class="upload-status" :class="item.state === 'failed' ? 'status-danger' : item.state === 'complete' && !item.duplicate ? 'status-success' : ''">{{ statusLabel(item) }}</span><span v-if="item.asset && !item.duplicate" class="upload-status" :class="item.asset.processing_status === 'ready' ? 'status-success' : ['failed', 'queue_failed'].includes(item.asset.processing_status) ? 'status-danger' : 'status-pending'">{{ processingLabels[item.asset.processing_status] }}</span></div>
          <div class="upload-file-meta"><span>{{ formatBytes(item.file.size) }}</span><span v-if="item.state === 'uploading'">{{ item.progressKnown ? `${item.progress}٪` : 'جارٍ نقل البيانات…' }}<span v-if="item.progressMode === 'acknowledged'"> · تم حفظ {{ formatBytes(item.acknowledgedBytes) }} من {{ formatBytes(item.file.size) }}</span></span><span v-if="item.duplicate">ملف مطابق موجود بالفعل؛ لم تُدمج البيانات الجديدة.</span><span v-else-if="item.state === 'complete'">تم حفظ الملف. <span v-if="item.asset.processing_status !== 'ready'">المعالجة منفصلة عن الرفع.</span></span></div>
          <progress v-if="item.state === 'uploading'" :value="item.progressKnown ? item.progress : undefined" max="100" :aria-label="`تقدم رفع ${item.file.name}`" />
          <p v-if="item.error" class="upload-row-error" role="alert">{{ item.error }}</p><p v-if="item.pollError" class="upload-row-error" role="alert">{{ item.pollError }} <button class="upload-text-button" @click="refreshItem(item).then(schedulePoll)">تحديث الحالة</button></p>
          <p v-if="item.linkState === 'linking'" class="upload-file-meta">جارٍ ربط الأصل…</p>
          <p v-else-if="item.linkState === 'linked'" class="upload-file-meta">{{ item.duplicate ? 'تم ربط الأصل المطابق' : 'اترفع واتربط' }}</p>
          <p v-else-if="item.linkState === 'failed'" class="upload-row-error" role="alert">{{ item.duplicate ? 'الأصل المطابق متربطش' : 'اترفع ومتربطش' }}. {{ item.linkError }}</p>
        </div>
        <div class="upload-row-actions">
          <button v-if="item.linkState === 'failed'" class="upload-action" :disabled="busy" @click="retryLink(item)"><AppIcon name="refresh" />إعادة محاولة الربط</button>
          <button v-if="item.state === 'failed' && (!item.restartRequired || linkEndpoint)" class="upload-action" :disabled="busy" @click="retry(item)"><AppIcon name="refresh" />{{ item.restartRequired ? 'بدء رفع الملف من جديد' : 'إعادة محاولة الرفع' }}</button>
          <button v-if="item.asset && ['failed', 'queue_failed'].includes(item.asset.processing_status)" class="upload-action" :disabled="busy || item.processingRetry" @click="retryProcessing(item)"><AppIcon name="refresh" />إعادة معالجة الملف</button>
          <a v-if="item.duplicate && item.asset?.id" class="upload-text-button" :href="`/assets/${item.asset.id}`">عرض في المكتبة</a>
          <a v-if="item.asset?.download_url && !item.duplicate" :href="item.asset.download_url" class="upload-text-button">تنزيل الملف</a>
          <a v-if="item.asset?.preview_url && !item.duplicate" :href="item.asset.preview_url" target="_blank" rel="noopener" class="upload-action" aria-label="فتح المعاينة"><AppIcon name="image" /></a>
          <button class="upload-remove" :disabled="busy || item.processingRetry" :aria-label="`${item.state === 'complete' || item.sessionState === 'complete' ? 'إزالة من قائمة الرفع' : 'إلغاء وإزالة من القائمة'}: ${item.file.name}`" title="إزالة من القائمة؛ لا يُحذف أي أصل محفوظ" @click="remove(item)"><AppIcon name="close" /></button>
        </div>
      </li></ul>
      <button v-if="linkEndpoint && !items.length && !skipped" class="mams-button mams-button-primary" disabled>رفع الملفات المحددة</button>
      <div v-if="!linkEndpoint" class="upload-summary">
        <p role="status"><span class="upload-summary-dot" />{{ newUploads.length }} ملفات جديدة محفوظة <span v-if="duplicateCount">· {{ duplicateCount }} ملفات مطابقة</span><small>الحجم الجديد المحفوظ: {{ formatBytes(newUploads.reduce((sum, item) => sum + item.file.size, 0)) }}</small></p>
        <div><button class="mams-button mams-button-primary" :disabled="busy || !items.some(item => item.state === 'waiting')" @click="uploadAll"><AppIcon name="cloud_upload" />{{ busy ? 'جارٍ الرفع…' : 'رفع الملفات المحددة' }}</button><a class="mams-button" href="/library">الانتقال إلى مكتبة الوسائط<AppIcon name="arrow_back" /></a></div>
      </div>
            <p v-if="dock && dockPoll.waiting.value && !dockPoll.exhausted.value" class="upload-file-meta" role="status">تعذّر تحديث حالة المعالجة. سنحاول تلقائيًا.</p>
            <button v-if="dock && dockPoll.exhausted.value" type="button" class="upload-text-button" @click="dockPoll.restart">تحديث حالة المعالجة</button>
          </div>
        </aside>
      </Teleport>
      <p class="upload-footnote">{{ linkEndpoint ? 'تُجمع ملفات المجلدات الفرعية في دفعة واحدة لهذه الوجهة. يمكنك إعادة محاولة ربط ملف محفوظ من القائمة.' : 'تُرفع الملفات بالتتابع. الاستكمال متاح ما دامت الصفحة والملفات مفتوحة. ربط الأصول بالمشروعات خطوة منفصلة من شاشة المشروع.' }}</p>
    </template>
  </section>
  <section v-else aria-labelledby="upload-title">
    <h1 id="upload-title" class="mb-3 text-3xl font-semibold">رفع الملفات</h1>
    <p class="mb-8 text-slate-400 leading-8">أضف الصور والفيديوهات وملفات العمل إلى المكتبة الخاصة. يُكتشف التطابق بمحتوى الملف؛ يظل الملف الموجود محفوظًا.</p>
    <p v-if="loading" role="status">جارٍ تحميل إعدادات الرفع…</p>
    <p v-if="error" role="alert" class="notice">{{ error }} <button v-if="!limits" class="underline" @click="loadLimits">إعادة المحاولة</button></p>
    <p v-if="props.requiredSensitive && !auth.isAdministrator" class="notice">هذا المشروع مقيّد. اطلب من مدير النظام رفع الأصل المقيّد ثم منحك صلاحية استخدامه.</p>
    <template v-if="limits && (!props.requiredSensitive || auth.isAdministrator)">
      <div class="panel text-center border-dashed" @dragover.prevent @drop.prevent="addFiles([...$event.dataTransfer.files])">
        <p class="mb-4 text-lg">اسحب الملفات إلى هنا أو اخترها من جهازك</p>
        <label class="primary inline-block cursor-pointer">اختيار الملفات<input ref="input" class="sr-only" type="file" multiple :accept="accepted" :disabled="busy" @change="addFiles([...$event.target.files])" /></label>
        <p class="mt-5 text-sm text-slate-400">حتى {{ Math.round(limits.max_file_bytes / 1024 ** 3 * 10) / 10 }} جيجابايت للملف · {{ limits.max_bulk_files }} ملفًا في الدفعة</p>
        <p class="mt-2 text-sm text-slate-400">استكمال الرفع بعد انقطاع الاتصال متاح ما دامت هذه الصفحة والملفات مفتوحة.</p>
      </div>
      <div class="my-6 grid gap-5 sm:grid-cols-2">
        <label class="field">ملاحظات مشتركة للدفعة<textarea v-model="notes" maxlength="10000" :disabled="busy" rows="2" class="rounded-lg border border-slate-600 bg-slate-950 p-3" /></label>
        <label v-if="auth.isAdministrator" class="flex items-center gap-3"><input v-model="effectiveSensitive" type="checkbox" :disabled="busy || props.requiredSensitive" />{{ props.requiredSensitive ? 'المخرج سيُحفظ كمحتوى مقيّد' : 'محتوى مقيّد يحتاج منح وصول صريح لغير المدير' }}</label>
      </div>
      <button class="primary mb-6" :disabled="busy || !items.some(item => item.state === 'waiting')" @click="uploadAll">{{ busy ? 'جارٍ الرفع…' : 'رفع الملفات المحددة' }}</button>
      <p v-if="!items.length" class="text-slate-400">لم يتم اختيار ملفات بعد.</p>
      <ul class="space-y-4" aria-label="قائمة الرفع">
        <li v-for="item in items" :key="item.id" class="panel">
          <div class="flex flex-wrap items-center justify-between gap-4"><strong dir="auto" class="break-all">{{ item.file.name }}</strong><span class="text-sm text-slate-400">{{ (item.file.size / 1024 ** 2).toFixed(2) }} ميجابايت</span></div>
          <div v-if="item.state === 'uploading'" class="my-4"><progress :value="item.progress" max="100" class="w-full" :aria-label="`تقدم رفع ${item.file.name}`" /><p role="status" class="text-sm text-slate-400">{{ item.progress }}٪</p></div>
          <p v-else-if="item.state === 'complete'" class="my-4 text-emerald-300" role="status">{{ item.duplicate ? 'ملف مطابق موجود بالفعل؛ تم الاحتفاظ بالنسخة الموجودة.' : 'تم حفظ الملف.' }} {{ processingLabels[item.asset.processing_status] }}</p>
          <p v-else-if="item.state === 'waiting'" class="my-4 text-slate-400">جاهز للرفع</p>
          <p v-if="item.error || item.pollError" role="alert" class="notice mt-4">{{ item.error || item.pollError }} <button v-if="item.pollError" @click="refreshItem(item).then(schedulePoll)">تحديث الحالة</button></p>
          <div class="flex flex-wrap gap-4 text-sm">
            <button v-if="item.state === 'failed' && !item.restartRequired" class="secondary" :disabled="busy" @click="retry(item)">إعادة محاولة الرفع</button>
            <button v-if="item.asset && ['failed', 'queue_failed'].includes(item.asset.processing_status)" class="secondary" :disabled="busy || item.processingRetry" @click="retryProcessing(item)">إعادة معالجة الملف</button>
            <a v-if="item.asset?.download_url" :href="item.asset.download_url" class="text-cyan-300 underline">تنزيل الملف</a>
            <a v-if="item.asset?.preview_url" :href="item.asset.preview_url" target="_blank" rel="noopener" class="text-cyan-300 underline">فتح المعاينة</a>
            <button class="text-slate-300 underline" :disabled="busy" @click="remove(item)">{{ item.state === 'complete' ? 'إزالة من قائمة الرفع' : 'إلغاء وإزالة من القائمة' }}</button>
          </div>
          <img v-if="item.asset?.thumbnail_url" :src="item.asset.thumbnail_url" alt="معاينة الملف المرفوع" class="mt-5 max-h-48 rounded-lg" />
        </li>
      </ul>
    </template>
  </section>
</template>
