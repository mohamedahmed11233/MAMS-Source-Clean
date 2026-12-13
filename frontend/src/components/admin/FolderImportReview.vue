<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { adminError } from '../../services/admin'
import AdminPager from './AdminPager.vue'

const props = defineProps({ job: { type: Object, required: true }, busy: Boolean })
const emit = defineEmits(['saved', 'busy'])
const endpoint = computed(() => 'folder-import/' + props.job.id + '/review/')
const types = { recurring_occasion: 'مشروع متكرر', ongoing: 'مشروع مستمر', one_time: 'مشروع لمرة واحدة' }
const actions = { review: 'للمراجعة', import: 'استيراد', skip: 'تخطٍّ', reject: 'مرفوض' }
const dates = { folder_name: 'اسم المجلد', capture_range: 'نطاق تواريخ الالتقاط', none: 'غير متاح' }
const editable = ['action', 'create_project', 'project_name', 'project_type', 'occurrence_title', 'occurrence_date', 'tags', 'sensitive', 'notes']
const filters = reactive({ action: '', needs_review: '', project: '', sensitive: '' })
const rows = ref([]), page = ref(1), count = ref(0), next = ref(false), loading = ref(false)
const error = ref(''), notice = ref(''), selected = ref([]), bulkAction = ref('import')
const editing = ref(null), draft = reactive({})
const projects = ref([]), tags = ref([])
const readonly = computed(() => props.job.attempt > 0)
let sequence = 0, lookupSequence = 0

async function load(number = 1) {
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get(endpoint.value, { params: { ...filters, page: number } })
    if (sequence !== request) return
    rows.value = data.results
    page.value = data.page
    count.value = data.count
    next.value = data.next
    selected.value = []
    editing.value = null
  } catch (failure) {
    if (sequence === request) error.value = adminError(failure)
  } finally {
    if (sequence === request) loading.value = false
  }
}

function edit(row) {
  if (editing.value === row.index) {
    editing.value = null
    return
  }
  editing.value = row.index
  Object.assign(draft, Object.fromEntries(editable.map(key => [key, String(row[key] ?? '')])))
}

async function save(edits) {
  if (props.busy || readonly.value || !edits.length) return
  emit('busy', true)
  error.value = ''
  notice.value = ''
  try {
    const { data } = await api.patch(endpoint.value, { revision: props.job.revision, edits })
    emit('saved', data)
    notice.value = 'تم حفظ المراجعة.'
    await load(page.value)
  } catch (failure) {
    error.value = adminError(failure)
  } finally {
    emit('busy', false)
  }
}

function saveRow() {
  const changes = { ...draft }
  if (changes.project_type !== 'recurring_occasion') {
    changes.occurrence_title = ''
    changes.occurrence_date = ''
  }
  if (changes.action === 'import' && (!changes.project_name.trim() ||
      (changes.project_type === 'recurring_occasion' && (!changes.occurrence_title.trim() || !changes.occurrence_date)))) {
    error.value = 'أدخل اسم المشروع، واسم المجلد وتاريخها للمشروع المتكرر.'
    return
  }
  save([{ index: editing.value, changes }])
}

function bulk() {
  save(selected.value.map(index => ({ index, changes: { action: bulkAction.value } })))
}

async function suggest(kind, value) {
  const request = ++lookupSequence
  try {
    const q = value.trim().slice(0, 200)
    const { data } = await api.get('library/options/', { params: { kind, q } })
    if (request === lookupSequence) (kind === 'project' ? projects : tags).value = data.results || []
  } catch {
    // Manual entry remains available.
  }
}

function list(value) {
  try { return JSON.parse(value || '[]') } catch { return [] }
}

onMounted(() => load())
onBeforeUnmount(() => { sequence++; lookupSequence++; emit('busy', false) })
</script>

<template>
  <section class="admin-card import-panel" aria-label="مراجعة خطة الاستيراد">
    <h2>مراجعة المجلدات</h2>
    <form class="import-fields" @submit.prevent="load()">
      <label>الإجراء<select v-model="filters.action"><option value="">الكل</option><option v-for="(label, key) in actions" :key="key" :value="key">{{ label }}</option></select></label>
      <label>حالة المراجعة<select v-model="filters.needs_review"><option value="">الكل</option><option value="true">توجد تنبيهات</option><option value="false">بلا تنبيهات</option></select></label>
      <label>المشروع<input v-model="filters.project" type="search" /></label>
      <label>الحساسية<select v-model="filters.sensitive"><option value="">الكل</option><option value="true">حساس</option><option value="false">عادي</option></select></label>
      <button class="mams-button" type="submit" :disabled="loading">تصفية المجلدات</button>
    </form>
    <p v-if="error" role="alert" class="admin-message admin-error">{{ error }}</p>
    <p v-if="notice" role="status" class="admin-message">{{ notice }}</p>
    <div v-if="!readonly" class="import-actions">
      <label>إجراء الصفوف المحددة<select v-model="bulkAction"><option value="import">استيراد</option><option value="review">للمراجعة</option><option value="skip">تخطٍّ</option></select></label>
      <button class="mams-button" type="button" :disabled="busy || !selected.length" @click="bulk">حفظ الإجراء للمحدد ({{ selected.length }})</button>
    </div>
    <p v-if="loading" role="status">جارٍ تحميل الصفوف…</p>
    <p v-else-if="!rows.length" class="admin-muted">لا توجد مجلدات تطابق التصفية.</p>
    <div v-else class="import-scroll">
      <table class="admin-table import-table">
        <thead><tr><th v-if="!readonly">تحديد</th><th>المجلد</th><th>المشروع والمجلد</th><th>الملفات</th><th>الإجراء</th><th v-if="!readonly">تعديل</th></tr></thead>
        <tbody v-for="row in rows" :key="row.index">
          <tr>
            <td v-if="!readonly"><input v-model="selected" type="checkbox" :value="row.index" :disabled="busy || !Number(row.supported_count)" :aria-label="'تحديد ' + row.folder_path" /></td>
            <td><bdi class="import-path">{{ row.folder_path }}</bdi>
              <details><summary>بيانات المصدر</summary>
                <p>مصدر التاريخ: {{ dates[row.date_source] }}</p>
                <p v-if="row.review_reason" class="import-warning" dir="auto">{{ row.review_reason }}</p>
                <p v-if="row.expected_duplicates !== ''">تطابق متوقع: {{ row.expected_duplicates }}</p>
                <ul><li v-for="(filename, index) in list(row.original_filenames)" :key="index"><bdi>{{ filename }}</bdi></li></ul>
                <ul v-if="Number(row.rejected_count)"><li v-for="(item, index) in list(row.rejected_reasons)" :key="index"><bdi>{{ Array.isArray(item) ? item.join(' — ') : item }}</bdi></li></ul>
              </details>
            </td>
            <td><bdi>{{ row.project_name }}</bdi><small>{{ types[row.project_type] }}<template v-if="row.occurrence_title"> · {{ row.occurrence_title }} · {{ row.occurrence_date || 'التاريخ للمراجعة' }}</template></small><small v-if="row.sensitive === 'true'">حساس</small></td>
            <td>{{ row.file_count }} إجماليًا<br />{{ row.supported_count }} صالح · {{ row.rejected_count }} مرفوض</td>
            <td><span class="admin-badge" :class="{ 'import-warning': row.action === 'review', 'admin-error': row.action === 'reject' }">{{ actions[row.action] }}</span></td>
            <td v-if="!readonly"><button type="button" class="mams-button" :disabled="busy" :aria-expanded="editing === row.index" @click="edit(row)">تعديل</button></td>
          </tr>
          <tr v-if="editing === row.index"><td colspan="6">
            <form class="import-fields import-edit" @submit.prevent="saveRow">
              <label>الإجراء<select v-model="draft.action"><option v-for="(label, key) in actions" :key="key" :value="key" :disabled="key === 'import' && !Number(row.supported_count)">{{ label }}</option></select></label>
              <label>إنشاء مشروع<select v-model="draft.create_project"><option value="false">استخدام مشروع موجود</option><option value="true">السماح بإنشاء مشروع</option></select></label>
              <label>اسم المشروع<input v-model="draft.project_name" maxlength="200" dir="auto" list="import-projects" @focus="suggest('project', draft.project_name)" @input="suggest('project', $event.target.value)" /></label>
              <datalist id="import-projects"><option v-for="project in projects" :key="project.id" :value="project.name" /></datalist>
              <label>نوع المشروع<select v-model="draft.project_type"><option v-for="(label, key) in types" :key="key" :value="key">{{ label }}</option></select></label>
              <template v-if="draft.project_type === 'recurring_occasion'">
                <label>اسم المجلد<input v-model="draft.occurrence_title" maxlength="200" dir="auto" /></label>
                <label>تاريخ المجلد<input v-model="draft.occurrence_date" type="date" /></label>
              </template>
              <label>الوسوم<input v-model="draft.tags" maxlength="4000" dir="auto" list="import-tags" placeholder="افصل الوسوم بـ ;" @focus="suggest('tag', '')" @input="suggest('tag', $event.target.value.split(';').at(-1))" /></label>
              <datalist id="import-tags"><option v-for="tag in tags" :key="tag.id" :value="[...draft.tags.split(';').slice(0, -1), tag.name].join(';')" /></datalist>
              <label>الحساسية<select v-model="draft.sensitive"><option value="false">عادي</option><option value="true">حساس</option></select></label>
              <label>ملاحظات<textarea v-model="draft.notes" maxlength="4000" dir="auto" /></label>
              <div class="import-actions"><button class="mams-button mams-button-primary" type="submit" :disabled="busy">حفظ الصف</button><button class="mams-button" type="button" @click="editing = null">إلغاء</button></div>
            </form>
          </td></tr>
        </tbody>
      </table>
    </div>
    <AdminPager :page="page" :count="count" :next="next" :busy="loading || busy" @page="load" />
  </section>
</template>
