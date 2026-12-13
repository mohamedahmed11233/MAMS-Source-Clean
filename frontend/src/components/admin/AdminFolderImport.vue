<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../../services/api'
import { adminBytes, adminDate, adminError } from '../../services/admin'
import AdminPager from './AdminPager.vue'
import FolderImportReview from './FolderImportReview.vue'
import FolderImportResults from './FolderImportResults.vue'
import '../../folder-import.css'

const route = useRoute(), router = useRouter()
const endpoint = 'folder-import/'
const states = {
  queued: 'في طابور المهام', scanning: 'جارٍ المسح', review: 'بانتظار المراجعة',
  validating: 'جارٍ التحقق من الخطة', validated: 'جاهز للتأكيد',
  applying: 'جارٍ التحقق أو تنفيذ الاستيراد', complete: 'مكتمل',
  complete_with_issues: 'مكتمل مع ملاحظات', failed: 'تعذّر الإكمال', queue_failed: 'طابور المهام غير متاح',
}
const stages = { scan: 'المسح', validate: 'التحقق', apply: 'الاستيراد' }
const applyStages = { preflight: 'إعادة التحقق من الملفات والمساحة', resolving_targets: 'تجهيز الوجهة', ingestion: 'حفظ الملف أو مطابقة أصله', relationships: 'حفظ الرابط والوسوم والمصدر', file_recorded: 'تسجيل نتيجة الملف' }
const activeStates = ['queued', 'scanning', 'validating', 'applying']
const counts = [
  ['processed_directories', 'المجلدات المنفّذة'], ['imported', 'مستورد جديد'], ['matched', 'مطابق'],
  ['already_completed', 'مكتمل سابقًا'], ['partial', 'مكتمل جزئيًا'], ['failed', 'فشل'],
  ['rejected', 'مرفوض'], ['skipped', 'تخطٍّ'],
]
const scanCounts = [
  ['rows', 'المجلدات'], ['supported', 'الملفات الصالحة'], ['rejected', 'الملفات المرفوضة'],
  ['source_bytes', 'حجم المصدر'], ['copy_bytes', 'مساحة النسخ المقدّرة'], ['free_bytes', 'المساحة المتاحة'],
  ['expected_duplicates', 'تطابق متوقع'], ['review', 'صفوف للمراجعة'],
]
const mode = ref('source'), roots = ref([]), alias = ref(''), browse = ref(null)
const hashed = ref(false), mapping = ref(''), allowTags = ref(false), confirmed = ref(false)
const busy = ref(false), loading = ref(false), error = ref(''), job = ref(null)
const history = ref({ results: [], count: 0, page: 1, next: false })
let timer, jobSequence = 0, sourceSequence = 0, alive = true
const active = computed(() => activeStates.includes(job.value?.status))
const scan = computed(() => job.value?.summary || (job.value?.operation === 'scan' ? job.value.progress : null))
const progress = computed(() => job.value?.attempt ? job.value.progress : null)
const processedFiles = computed(() => counts.slice(1, -1).reduce((sum, [key]) => sum + (progress.value?.[key] || 0), 0))
const jobUrl = computed(() => endpoint + job.value?.id + '/')
const preview = computed(() => job.value?.status === 'validated' ? job.value.confirmation : null)

function message(failure) {
  const payload = failure.response?.data
  const detail = payload?.detail || (Array.isArray(payload) ? payload[0] : '')
  return typeof detail === 'string' && detail ? detail : adminError(failure)
}

async function loadRoots() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get(endpoint + 'roots/')
    roots.value = data.roots
  } catch (failure) { error.value = message(failure) }
  finally { loading.value = false }
}

async function listDirectory(path = '', page = 1) {
  const seq = ++sourceSequence
  if (!alias.value) { browse.value = null; loading.value = false; return }
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get(endpoint + 'directories/', { params: { root_alias: alias.value, subpath: path, page } })
    if (seq === sourceSequence) browse.value = data
  } catch (failure) { if (seq === sourceSequence) error.value = message(failure) }
  finally { if (seq === sourceSequence) loading.value = false }
}

function changeRoot() {
  browse.value = null
  listDirectory()
}

function schedule(data) {
  clearTimeout(timer)
  if (alive && activeStates.includes(data.status)) {
    timer = setTimeout(() => loadJob(data.id, true), 1500)
  }
}

async function loadJob(id, polling = false) {
  const seq = ++jobSequence
  if (!polling) loading.value = true
  try {
    const { data } = await api.get(endpoint + id + '/')
    if (seq !== jobSequence || !alive) return
    job.value = data
    error.value = ''
    if (!polling) allowTags.value = !!data.create_missing_tags
    schedule(data)
  } catch (failure) {
    if (seq === jobSequence) error.value = message(failure)
  } finally {
    if (seq === jobSequence && !polling) loading.value = false
  }
}

function openJob(id) {
  return router.replace({ name: 'security', query: { tab: 'folder-import', job: id } })
}

function navigate(view) {
  mode.value = view
  error.value = ''
  router.replace({ name: 'security', query: { tab: 'folder-import' } })
  if (view === 'history') loadHistory()
}

async function loadHistory(page = 1) {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get(endpoint, { params: { page } })
    history.value = data
  } catch (failure) { error.value = message(failure) }
  finally { loading.value = false }
}

async function startScan() {
  if (busy.value || loading.value || !browse.value) return
  let rules
  try { rules = mapping.value.trim() ? JSON.parse(mapping.value) : { rules: [] } }
  catch { error.value = 'قواعد الربط ليست JSON صالحًا.'; return }
  busy.value = true
  error.value = ''
  try {
    const { data } = await api.post(endpoint, { root_alias: alias.value, subpath: browse.value.path, hashed: hashed.value, mapping: rules })
    await openJob(data.id)
  } catch (failure) { error.value = message(failure) }
  finally { busy.value = false }
}

function saved(data) {
  job.value = data
  confirmed.value = false
  schedule(data)
}

async function act(action, payload) {
  if (active.value || busy.value) return
  const id = job.value.id
  busy.value = true
  error.value = ''
  try {
    const { data } = await api.post(jobUrl.value + action + '/', payload)
    if (job.value?.id === id && alive) saved(data)
  } catch (failure) { if (job.value?.id === id) error.value = message(failure) }
  finally { busy.value = false }
}

function verify() {
  act('validate-plan', { revision: job.value.revision, create_missing_tags: allowTags.value })
}

function apply() {
  if (preview.value && confirmed.value) {
    act('apply', { revision: job.value.revision, validation_id: job.value.validated_token, confirmed: true })
  }
}

function retry(files = []) {
  act('retry', { request_id: crypto.randomUUID(), files })
}

function display(value, key) {
  if (key.endsWith('_bytes')) return adminBytes(value)
  return value == null ? '—' : Number(value).toLocaleString('ar-EG')
}

watch(() => route.query.job, id => {
  clearTimeout(timer)
  jobSequence++
  job.value = null
  confirmed.value = false
  if (typeof id === 'string' && id) {
    mode.value = 'job'
    loadJob(id)
  } else if (mode.value === 'job') {
    mode.value = 'source'
  }
}, { immediate: true })
onMounted(() => { if (mode.value === 'source') loadRoots() })
watch(mode, value => {
  if (value === 'source' && !roots.value.length) loadRoots()
})
onBeforeUnmount(() => { alive = false; jobSequence++; sourceSequence++; clearTimeout(timer) })
</script>

<template>
  <div class="folder-import" dir="rtl" lang="ar">
    <header class="admin-heading">
      <div><h1>استيراد المجلدات</h1><p class="admin-muted">استورد الوسائط من مجلدات الخادم بعد مراجعة وجهة كل مجلد.</p></div>
      <div class="admin-actions">
        <button class="mams-button" type="button" :disabled="busy" @click="navigate('source')">مسح جديد</button>
        <button class="mams-button" type="button" :disabled="busy" @click="navigate('history')">سجل الاستيراد</button>
      </div>
    </header>
    <p v-if="error" class="admin-message admin-error" role="alert">{{ error }}</p>

    <section v-if="mode === 'source'" class="admin-card import-panel" aria-label="مصدر الاستيراد">
      <h2>اختر مجلد المصدر</h2>
      <label class="import-source-label">المصدر المعتمد<select v-model="alias" @change="changeRoot"><option value="">اختر المصدر</option><option v-for="root in roots" :key="root" :value="root">{{ root }}</option></select></label>
      <p v-if="loading" role="status">جارٍ تحميل المجلدات…</p>
      <p v-else-if="!roots.length" class="admin-muted">لا توجد مصادر استيراد معتمدة. <button type="button" class="mams-button" @click="loadRoots">إعادة تحميل المصادر</button></p>
      <template v-if="browse">
        <div class="import-actions import-directory">
          <span>المجلد المحدد <bdi>{{ browse.root_alias }} / {{ browse.path === '.' ? '' : browse.path }}</bdi></span>
          <button v-if="browse.parent !== null" type="button" class="mams-button" :disabled="loading || busy" @click="listDirectory(browse.parent)">المجلد الأب</button>
          <button type="button" class="mams-button" :disabled="loading || busy" @click="listDirectory(browse.path, browse.page)">تحديث المجلد</button>
        </div>
        <ul v-if="browse.results.length" class="import-folders">
          <li v-for="entry in browse.results" :key="entry.path"><button class="mams-button" type="button" :disabled="loading || busy" @click="listDirectory(entry.path)"><bdi>{{ entry.name }}</bdi></button></li>
        </ul>
        <p v-else class="admin-muted">لا توجد مجلدات فرعية متاحة.</p>
        <AdminPager :page="browse.page" :count="browse.count" :next="browse.next" :busy="loading || busy" @page="listDirectory(browse.path, $event)" />
        <label class="import-check"><input v-model="hashed" type="checkbox" /> حساب التطابق المتوقع باستخدام البصمة</label>
        <details>
          <summary>قواعد الربط الاختيارية</summary>
          <label class="import-source-label">قواعد الربط بصيغة JSON<textarea v-model="mapping" maxlength="16000" dir="ltr" rows="4" placeholder='{"rules":[]}' /></label>
        </details>
        <div><button class="mams-button mams-button-primary" type="button" :disabled="loading || busy" @click="startScan">مسح المجلد المحدد</button></div>
      </template>
      <button v-else-if="alias && error" class="mams-button" type="button" :disabled="loading" @click="listDirectory()">إعادة تحميل المجلد</button>
    </section>

    <section v-else-if="mode === 'history'" class="admin-card import-panel" aria-label="سجل الاستيراد">
      <div class="import-actions"><h2>سجل الاستيراد</h2><button class="mams-button" type="button" :disabled="loading" @click="loadHistory(history.page)">تحديث السجل</button></div>
      <p v-if="loading" role="status">جارٍ تحميل السجل…</p>
      <p v-else-if="!history.results.length" class="admin-muted">لا توجد مهام استيراد محفوظة.</p>
      <div v-else class="import-scroll"><table class="admin-table import-table">
        <thead><tr><th>المصدر</th><th>مدير النظام</th><th>أُنشئت</th><th>اكتملت</th><th>الحالة</th><th>الملفات</th><th>عرض</th></tr></thead>
        <tbody><tr v-for="entry in history.results" :key="entry.id">
          <td><bdi class="import-path">{{ entry.root_alias }} / {{ entry.subpath }}</bdi></td>
          <td>{{ entry.owner_name }}</td><td>{{ adminDate(entry.created_at) }}</td><td>{{ adminDate(entry.completed_at) }}</td>
          <td>{{ states[entry.status] }}</td><td><template v-if="entry.summary">صالح {{ entry.summary.supported }} · ناجح {{ (entry.progress?.imported || 0) + (entry.progress?.matched || 0) + (entry.progress?.already_completed || 0) }}<br />جزئي {{ entry.progress?.partial || 0 }} · فشل {{ entry.progress?.failed || 0 }} · مرفوض {{ entry.progress?.rejected ?? entry.summary.rejected }}</template><template v-else>—</template></td>
          <td><button class="mams-button" type="button" @click="openJob(entry.id)">فتح المهمة</button></td>
        </tr></tbody>
      </table></div>
      <AdminPager :page="history.page" :count="history.count" :next="history.next" :busy="loading" @page="loadHistory" />
    </section>

    <template v-else>
      <p v-if="loading && !job" role="status">جارٍ تحميل مهمة الاستيراد…</p>
      <button v-else-if="error && !job" class="mams-button" type="button" @click="loadJob(route.query.job)">إعادة تحميل المهمة</button>
      <template v-if="job">
        <section class="admin-card import-panel" aria-label="حالة المهمة">
          <div class="import-actions">
            <h2>حالة المهمة</h2><span class="admin-badge" role="status">{{ states[job.status] }}</span>
            <button class="mams-button" type="button" :disabled="busy" @click="loadJob(job.id)">تحديث الحالة</button>
            <a v-if="job.revision" class="mams-button" :href="'/api/' + jobUrl + 'export-plan/'">تنزيل الخطة CSV</a>
          </div>
          <div class="import-actions admin-muted"><bdi>{{ job.root_alias }} / {{ job.subpath }}</bdi><span>المرحلة: {{ stages[job.operation] }}</span><span>آخر تحديث: {{ adminDate(job.updated_at) }}</span></div>
          <p v-if="job.error" role="alert" class="admin-message admin-error" dir="auto">{{ job.error }}</p>
          <p v-if="progress?.stage" class="admin-muted">{{ applyStages[progress.stage] }}</p>
          <div v-if="scan" class="import-metrics"><div v-for="[key, label] in scanCounts" :key="key"><small>{{ label }}</small><strong>{{ display(scan[key], key) }}</strong></div></div>
          <div v-if="progress" class="import-metrics">
            <div><small>الملفات التي تمت معاينتها للتنفيذ</small><strong>{{ display(processedFiles, 'files') }}</strong></div>
            <div v-for="[key, label] in counts" :key="key"><small>{{ label }}</small><strong>{{ display(progress[key], key) }}</strong></div>
          </div>
          <div v-if="job.status === 'queue_failed' || job.interrupted || (job.operation === 'scan' && job.status === 'failed')">
            <button class="mams-button" type="button" :disabled="busy || active" @click="retry()">إعادة محاولة المهمة</button>
          </div>
        </section>

        <FolderImportReview v-if="job.revision && !active" :key="job.id" :job="job" :busy="busy" @saved="saved" @busy="busy = $event" />
        <section v-if="job.revision && !job.attempt && !active && !preview" class="admin-card import-panel">
          <label class="import-check"><input v-model="allowTags" type="checkbox" /> السماح بإنشاء الوسوم الناقصة</label>
          <div><button class="mams-button mams-button-primary" type="button" :disabled="busy" @click="verify">التحقق قبل التنفيذ</button></div>
        </section>

        <section v-if="preview" class="admin-card import-panel" aria-label="تأكيد الاستيراد">
          <h2>تأكيد الاستيراد</h2>
          <p><bdi>{{ job.root_alias }} / {{ job.subpath }}</bdi></p>
          <div class="import-metrics">
            <div v-for="[key, label] in [['directories', 'المجلدات المعتمدة'], ['supported', 'صالح'], ['rejected', 'مرفوض'], ['sensitive', 'ملفات حساسة'], ['expected_duplicates', 'تطابق متوقع'], ['copy_bytes', 'المساحة المطلوبة'], ['free_bytes', 'المساحة المتاحة']]" :key="key"><small>{{ label }}</small><strong>{{ display(preview[key], key) }}</strong></div>
          </div>
          <p v-if="preview.rejected" class="import-warning">سيظهر سبب رفض الملفات غير الصالحة في النتائج.</p>
          <details v-if="preview.warnings?.length"><summary>تنبيهات المراجعة</summary><ul><li v-for="warning in preview.warnings" :key="warning.folder"><bdi>{{ warning.folder }}</bdi> · <bdi>{{ warning.reason }}</bdi></li></ul></details>
          <details open><summary>المشروعات والمجلدات</summary>
            <ul><li v-for="(project, index) in preview.projects" :key="index"><bdi>{{ project.name }}</bdi> · {{ project.new ? 'سيُنشأ' : 'موجود' }}</li></ul>
            <ul><li v-for="(occurrence, index) in preview.occurrences" :key="index"><bdi>{{ occurrence.project }} / {{ occurrence.title }}</bdi> · {{ occurrence.date }} · {{ occurrence.new ? 'ستُنشأ' : 'موجودة' }}</li></ul>
          </details>
          <p>الوسوم: <bdi>{{ preview.tags.join('، ') || '—' }}</bdi></p>
          <p v-if="preview.new_tags.length">وسوم ستُنشأ: <bdi>{{ preview.new_tags.join('، ') }}</bdi></p>
          <label class="import-check"><input v-model="confirmed" type="checkbox" /> أوافق على نسخ الملفات إلى MAMS مع الحفاظ على الملفات الأصلية في المصدر.</label>
          <div><button class="mams-button mams-button-primary" type="button" :disabled="busy || !confirmed" @click="apply">ابدأ الاستيراد</button></div>
        </section>

        <FolderImportResults v-if="job.attempt" :key="job.id" :job="job" :busy="busy || active" @retry="retry" />
      </template>
    </template>
  </div>
</template>
