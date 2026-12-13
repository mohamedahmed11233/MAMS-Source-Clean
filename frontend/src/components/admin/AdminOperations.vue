<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { adminBytes, adminDate, adminError, adminSections, resourceLabels } from '../../services/admin'
import AdminPager from './AdminPager.vue'

const props = defineProps({ section: String })
const items = ref([]), storage = ref(null), limits = ref(null)
const page = ref(1), count = ref(0), next = ref(false)
const loading = ref(false), busy = ref(false), error = ref(''), notice = ref('')
const filters = reactive({ resource: '', action: '', actor: '', object_id: '', object_key: '', from: '', to: '' })
const applied = ref({})
const confirmRestore = ref(null)
let sequence = 0
const states = { running: 'قيد التشغيل', complete: 'مكتملة', failed: 'فشلت', expired: 'منتهية الصلاحية' }
const alerts = { capacity: 'اقترب التخزين من الحد المحدد', backup_unconfigured: 'مسار النسخ الاحتياطي غير مضبوط', backup_stale: 'لا توجد نسخة ناجحة خلال آخر 26 ساعة' }
const running = computed(() => items.value.filter(row => row.state === 'running'))
async function load(number = 1) {
  const current = ++sequence
  loading.value = true
  error.value = ''
  try {
    if (props.section === 'storage') {
      const results = await Promise.allSettled([api.get('security/storage/'), api.get('upload-limits/')])
      if (current !== sequence) return
      storage.value = results[0].status === 'fulfilled' ? results[0].value.data : null
      limits.value = results[1].status === 'fulfilled' ? results[1].value.data : null
      if (results.some(result => result.status === 'rejected')) error.value = 'تعذر تحميل بعض بيانات التخزين والرفع.'
    } else {
      const { data } = await api.get(`security/${props.section}/`, { params: { page: number, ...(props.section === 'audit' ? applied.value : {}) } })
      if (current !== sequence) return
      items.value = data.results
      count.value = data.count
      page.value = number
      next.value = Boolean(data.next)
    }
  } catch (failure) { if (current === sequence) error.value = adminError(failure) }
  finally { if (current === sequence) loading.value = false }
}
function search() {
  if (filters.from && filters.to && filters.from > filters.to) { error.value = 'يجب أن يسبق تاريخ البداية تاريخ النهاية.'; return }
  applied.value = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== '').map(([key, value]) =>
    [key, ['from', 'to'].includes(key) ? new Date(value).toISOString() : value]))
  load()
}
async function act(url, payload = {}) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    await api.post(url, payload)
    notice.value = props.section === 'backups' ? 'تم قبول طلب النسخ في طابور المهام. حدّث السجل لمتابعة حالته.' : 'تم تنفيذ الإجراء.'
    confirmRestore.value = null
    await load(props.section === 'recycle' && items.value.length === 1 ? Math.max(1, page.value - 1) : page.value)
  } catch (failure) { error.value = adminError(failure) }
  finally { busy.value = false }
}
const eligibility = value => value ? (new Date(value) > new Date() ? `مؤهل بعد ${adminDate(value)}` : 'حان موعد الأهلية؛ قد تمنع المراجع الحذف') : '—'
onMounted(() => load())
onBeforeUnmount(() => sequence++)
</script>

<template>
  <header class="admin-heading">
    <div><h1>{{ adminSections[section].label }}</h1></div>
    <div class="admin-actions"><button v-if="section === 'backups'" class="mams-button mams-button-primary" :disabled="busy" @click="act('security/backups/run/')">طلب نسخة احتياطية</button><button class="mams-button" :disabled="loading || busy" @click="load(page)">تحديث</button></div>
  </header>
  <p v-if="error" role="alert" class="admin-message admin-error">{{ error }} <button class="mams-button" :disabled="loading" @click="load(page)">إعادة المحاولة</button></p>
  <p v-if="notice" role="status" class="admin-message">{{ notice }}</p>
  <p v-if="loading" role="status" class="admin-muted">جارٍ التحميل…</p>
  <template v-if="section === 'storage'">
    <section v-if="storage" class="admin-card admin-storage">
      <h2>مساحة التخزين</h2><div class="admin-storage-metrics"><div><small>السعة الإجمالية</small><strong>{{ adminBytes(storage.total_bytes) }}</strong></div><div><small>المساحة المستخدمة</small><strong>{{ adminBytes(storage.used_bytes) }} ({{ storage.used_percent }}٪)</strong></div><div><small>المساحة المتاحة</small><strong>{{ adminBytes(storage.free_bytes) }}</strong></div></div>
      <progress :value="storage.used_percent" max="100" aria-label="نسبة استخدام التخزين" /><p class="admin-muted">حد التنبيه {{ storage.threshold_percent }}٪</p>
    </section>
    <div class="admin-two-columns">
      <section v-if="storage" class="admin-card admin-storage"><h2>إعدادات النسخ الاحتياطي والاحتفاظ <span class="admin-badge">للقراءة فقط</span></h2><dl><div><dt>الوجهة</dt><dd>{{ storage.backup_configured ? 'مضبوطة على الخادم' : 'مسار النسخ الاحتياطي غير مضبوط' }}</dd></div><div><dt>مدة الاحتفاظ</dt><dd>{{ storage.backup_retention_days }} يومًا</dd></div></dl></section>
      <section v-if="limits" class="admin-card admin-storage"><h2>حدود الرفع والصيغ المقبولة <span class="admin-badge">للقراءة فقط</span></h2><dl><div v-for="[label, key] in [['الحد الأقصى للملف','max_file_bytes'],['الرفع المباشر','max_direct_bytes'],['حجم الجزء','chunk_bytes'],['إجمالي الرفع الجماعي','max_bulk_bytes']]" :key="key"><dt>{{ label }}</dt><dd>{{ adminBytes(limits[key]) }}</dd></div><div><dt>عدد ملفات الرفع الجماعي</dt><dd>{{ limits.max_bulk_files }}</dd></div></dl><div class="admin-formats"><span v-for="format in Object.values(limits.formats || {}).flat()" :key="format" class="admin-badge" dir="ltr">{{ format }}</span></div></section>
    </div>
    <section v-if="storage?.alerts.length" class="admin-card admin-storage"><h2>تنبيهات التخزين</h2><div v-for="alert in storage.alerts" :key="alert.id" class="admin-alert-row"><span>{{ alerts[alert.kind] || alert.kind }}</span><button class="mams-button" :disabled="busy" @click="act('security/storage/', { acknowledge: alert.id })">تعليم كمراجَع</button></div></section>
  </template>
  <template v-else>
    <form v-if="section === 'audit'" class="admin-card admin-filter-grid" aria-label="فلاتر سجل النشاط" @submit.prevent="search">
      <label>المورد<select v-model="filters.resource"><option value="">جميع الموارد</option><option v-for="(label,key) in resourceLabels" :key="key" :value="key">{{ label }}</option><option value="users.user">مستخدم</option><option value="security.backuprun">نسخ احتياطي</option></select></label>
      <label>الإجراء<input v-model="filters.action" maxlength="100" /></label><label>رقم المنفّذ<input v-model="filters.actor" type="number" min="1" /></label><label>رقم العنصر<input v-model="filters.object_id" type="number" min="1" /></label><label>معرّف العنصر<input v-model="filters.object_key" maxlength="100" /></label>
      <label>من (توقيت الجهاز)<input v-model="filters.from" type="datetime-local" /></label><label>إلى (توقيت الجهاز)<input v-model="filters.to" type="datetime-local" /></label><button class="mams-button mams-button-primary" :disabled="loading">بحث في السجل</button>
    </form>
    <p v-if="section === 'recycle'" class="admin-message">تبدأ أهلية التنظيف بعد 30 يومًا من الحذف. قد تؤخّر المراجع المرتبطة الحذف النهائي.</p>
    <p v-if="section === 'backups'" class="admin-message">النسخ يشمل قاعدة البيانات والملفات. الاستعادة تتم بواسطة مشغّل النظام إلى قاعدة ومجلد جديدين.</p>
    <div v-if="section === 'backups' && running.length" class="admin-card admin-storage"><h2>عمليات قيد التشغيل</h2><p v-for="run in running" :key="run.id"><bdi>{{ run.id }}</bdi> · {{ adminDate(run.created_at) }} · قيد التشغيل</p></div>
    <div v-if="confirmRestore" class="admin-card admin-form" role="group" aria-label="تأكيد الاستعادة"><p>استعادة «{{ confirmRestore.label }}»؟</p><div class="admin-actions"><button class="mams-button mams-button-primary" :disabled="busy" @click="act(`security/recycle/${confirmRestore.id}/restore/`)">تأكيد الاستعادة</button><button class="mams-button" :disabled="busy" @click="confirmRestore = null">إلغاء</button></div></div>
    <section class="admin-card admin-table-wrap">
      <table class="admin-table">
        <thead><tr v-if="section === 'recycle'"><th>اسم العنصر</th><th>النوع</th><th>تاريخ الحذف</th><th>أهلية التنظيف</th><th>الإجراء</th></tr>
          <tr v-else-if="section === 'audit'"><th>الوقت</th><th>المنفّذ</th><th>الإجراء</th><th>المورد ومعرّف العنصر</th><th>الحالة</th></tr>
          <tr v-else><th>المعرّف</th><th>الحالة</th><th>تاريخ البدء</th><th>تاريخ الانتهاء</th><th>عدد الملفات</th><th>ملاحظات</th></tr></thead>
        <tbody>
          <tr v-if="!items.length"><td :colspan="section === 'backups' ? 6 : 5" class="admin-empty">{{ loading ? 'جارٍ التحميل…' : error ? 'تعذر تحميل السجلات.' : 'لا توجد سجلات متاحة.' }}</td></tr>
          <template v-for="item in items" :key="item.id">
            <tr v-if="section === 'recycle'"><td dir="auto"><strong>{{ item.label }}</strong></td><td>{{ resourceLabels[item.resource] || item.resource }}</td><td>{{ adminDate(item.deleted_at) }}</td><td><span class="admin-badge">{{ eligibility(item.expires_at) }}</span></td><td><button class="mams-button" :disabled="busy" @click="confirmRestore = item">استعادة</button></td></tr>
            <tr v-else-if="section === 'audit'"><td>{{ adminDate(item.created_at) }}</td><td dir="auto">{{ item.actor_username || 'مهمة نظام / جلسة غير مسجلة' }}</td><td dir="auto">{{ item.action }}</td><td>{{ resourceLabels[item.resource] || item.resource }} <small dir="auto">{{ item.object_key || item.object_id || '—' }}</small></td><td>{{ item.status || '—' }}</td></tr>
            <tr v-else><td dir="auto">{{ item.id }}</td><td><span class="admin-badge" :class="{ 'is-danger': item.state === 'failed' }">{{ states[item.state] || item.state }}</span></td><td>{{ adminDate(item.created_at) }}</td><td>{{ adminDate(item.completed_at) }}</td><td>{{ item.manifest?.file_count ?? '—' }}</td><td dir="auto">{{ item.error_code || '—' }}</td></tr>
          </template>
        </tbody>
      </table>
      <AdminPager :page="page" :count="count" :length="items.length" :next="next" :busy="busy || loading" @page="load" />
    </section>
  </template>
</template>
