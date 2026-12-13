<script setup>
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { api } from '../../services/api'
import { adminError } from '../../services/admin'
import AdminPager from './AdminPager.vue'

const props = defineProps({ job: { type: Object, required: true }, busy: Boolean })
const emit = defineEmits(['retry'])
const statuses = {
  imported: 'مستورد', matched: 'مطابق', already_completed: 'مكتمل سابقًا',
  partial: 'مكتمل جزئيًا', failed: 'فشل', rejected: 'مرفوض', skipped: 'تم التخطي',
}
const values = {
  new: 'أصل جديد', matched: 'أصل مطابق', linked: 'تم الربط', applied: 'تمت الإضافة',
  not_requested: 'غير مطلوبة', recorded: 'تم التسجيل', existing: 'موجود مسبقًا',
  rolled_back: 'تم التراجع', not_started: 'لم يبدأ', ready: 'جاهز', pending: 'في الانتظار',
  processing: 'قيد المعالجة', failed: 'فشلت المعالجة', queue_failed: 'لم يدخل الطابور',
}
const filters = reactive({ q: '', status: '', attempt: '' })
const rows = ref([]), page = ref(1), next = ref(false), count = ref(0)
const loading = ref(false), error = ref(''), selected = ref([])
let sequence = 0

async function load(number = 1) {
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const params = { q: filters.q, status: filters.status, page: number }
    if (filters.attempt) params.attempt = filters.attempt
    const { data } = await api.get('folder-import/' + props.job.id + '/results/', { params })
    if (sequence !== request) return
    rows.value = data.results
    page.value = data.page
    count.value = data.count
    next.value = data.next
    selected.value = []
  } catch (failure) {
    if (sequence === request) error.value = adminError(failure)
  } finally {
    if (sequence === request) loading.value = false
  }
}

const retryable = row => !filters.attempt && ['partial', 'failed'].includes(row.status) && row.retryable === 'true' && row.relative_path
watch(() => [props.job.attempt, props.job.status], () => load(page.value))
onMounted(() => load())
onBeforeUnmount(() => sequence++)
</script>

<template>
  <section class="admin-card import-panel" aria-label="نتائج الاستيراد">
    <div class="import-actions">
      <h2>نتائج الملفات</h2>
      <a class="mams-button" :href="'/api/folder-import/' + job.id + '/export-results/' + (filters.attempt ? '?attempt=' + filters.attempt : '')">تنزيل النتائج CSV</a>
    </div>
    <form class="import-fields" @submit.prevent="load()">
      <label>بحث في نتائج الملفات<input v-model="filters.q" type="search" dir="auto" /></label>
      <label>حالة النتيجة<select v-model="filters.status"><option value="">الكل</option><option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option></select></label>
      <label v-if="job.attempt > 1">المحاولة<select v-model="filters.attempt"><option value="">أحدث نتيجة لكل ملف</option><option v-for="number in job.attempt" :key="number" :value="number">{{ number }}</option></select></label>
      <button class="mams-button" type="submit" :disabled="loading">تحديث النتائج</button>
    </form>
    <button v-if="selected.length" class="mams-button" :disabled="busy" type="button" @click="emit('retry', selected)">إعادة محاولة الملفات المحددة ({{ selected.length }})</button>
    <p v-if="error" role="alert" class="admin-message admin-error">{{ error }}</p>
    <p v-if="loading" role="status">جارٍ تحميل النتائج…</p>
    <p v-else-if="!rows.length" class="admin-muted">لا توجد نتائج مطابقة حتى الآن.</p>
    <div v-else class="import-scroll">
      <table class="admin-table import-table">
        <thead><tr><th>الملف</th><th>المشروع والمجلد</th><th>النتيجة</th><th>تفاصيل التنفيذ</th><th>الإجراء</th></tr></thead>
        <tbody><tr v-for="(row, index) in rows" :key="row.relative_path + index">
          <td><strong><bdi>{{ row.original_filename || row.folder_path }}</bdi></strong><small class="import-path"><bdi>{{ row.relative_path }}</bdi></small></td>
          <td><bdi>{{ row.project_name || '—' }}</bdi><small><bdi>{{ row.occurrence_title }}</bdi></small></td>
          <td><span class="admin-badge">{{ statuses[row.status] }}</span><small v-if="row.reason" dir="auto">{{ row.reason }}</small><small v-if="retryable(row)">قابل لإعادة المحاولة</small></td>
          <td><details><summary>تفاصيل التنفيذ</summary>
            <dl class="import-results-facts">
              <div v-for="[label, key] in [['الحفظ', 'asset_result'], ['الربط', 'link_status'], ['الوسوم', 'tag_status'], ['مصدر الملف', 'provenance_status'], ['المعالجة', 'processing_status']]" :key="key"><dt>{{ label }}</dt><dd>{{ values[row[key]] || '—' }}</dd></div>
            </dl>
          </details></td>
          <td>
            <RouterLink v-if="row.asset_id" :to="'/assets/' + row.asset_id">الأصل #{{ row.asset_id }}</RouterLink>
            <label v-if="retryable(row)" class="import-retry"><input v-model="selected" type="checkbox" :value="row.relative_path" :disabled="busy" /> تحديد للمحاولة</label>
          </td>
        </tr></tbody>
      </table>
    </div>
    <AdminPager :page="page" :count="count" :next="next" :busy="loading" @page="load" />
  </section>
</template>
