<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { workflowError } from '../services/workflow'
import LibraryLookup from '../components/LibraryLookup.vue'
import '../calendar.css'
const auth = useAuthStore(), events = ref([]), loading = ref(false), error = ref(''), busy = ref(false), notice = ref('')
const canEdit = computed(() => ['administrator', 'editor'].includes(auth.user?.role))
const dateFormatter = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo', year: 'numeric', month: '2-digit', day: '2-digit' })
const timeFormatter = new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Cairo', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
function dayOf(value) {
  const parts = Object.fromEntries(dateFormatter.formatToParts(new Date(value)).map(item => [item.type, item.value]))
  return `${parts.year}-${parts.month}-${parts.day}`
}
const today = dayOf(new Date()), month = ref(today.slice(0, 7)), page = ref(1), next = ref(false), count = ref(null)
const defaults = () => ({ project: '', frequency: 'weekly', interval: 1, start_date: '', end_date: '', day_of_week: 4, day_of_month: 1, starts_time: '10:00', reminder_hours: 24, timezone: 'Africa/Cairo', enabled: true })
const form = reactive(defaults()), chosenSchedule = ref(null), existing = ref([]), schedulePage = ref(1), scheduleNext = ref(false), schedulesLoading = ref(false), scheduleError = ref('')
const kinds = { occurrence: 'مجلد', scheduled: 'موعد متكرر مخطط', occurrence_deadline: 'موعد نهائي للمجلد', project_deadline: 'موعد نهائي للمشروع' }
const weekdays = ['الاثنين','الثلاثاء','الأربعاء','الخميس','الجمعة','السبت','الأحد']
const validMonth = computed(() => /^(19\d{2}|[2-9]\d{3})-(0[1-9]|1[0-2])$/.test(month.value) && month.value <= '9998-12')
const range = computed(() => {
  const value = validMonth.value ? month.value : today.slice(0, 7)
  const [year, number] = value.split('-').map(Number)
  return { start: `${value}-01`, end: `${value}-${new Date(Date.UTC(year, number, 0)).getUTCDate()}` }
})
const monthLabel = computed(() => new Intl.DateTimeFormat('ar-EG', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${range.value.start}T12:00:00Z`)))
const cells = computed(() => {
  const start = new Date(`${range.value.start}T12:00:00Z`), offset = (start.getUTCDay() + 6) % 7, days = Number(range.value.end.slice(-2))
  return Array.from({ length: Math.ceil((offset + days) / 7) * 7 }, (_, index) => {
    const date = new Date(start); date.setUTCDate(1 - offset + index)
    const key = date.toISOString().slice(0, 10)
    return { key, day: date.getUTCDate(), current: key.slice(0, 7) === month.value }
  })
})
const grouped = computed(() => {
  const groups = new Map()
  for (const event of events.value) { const key = dayOf(event.at); if (!groups.has(key)) groups.set(key, []); groups.get(key).push(event) }
  return groups
})
const pageCount = computed(() => count.value === null ? null : Math.max(1, Math.ceil(count.value / 100)))
const number = value => Number(value).toLocaleString('ar-EG')
const clock = event => timeFormatter.format(new Date(event.at))
const eventLabel = event => `${kinds[event.kind]} · ${clock(event)} · ${event.title}${event.state === 'skipped' ? ' · تم تخطي المجلد' : ''}`
let sequence = 0, scheduleSequence = 0, disposed = false
function moveMonth(offset) {
  if (busy.value || !validMonth.value) return
  const date = new Date(`${month.value}-01T12:00:00Z`); date.setUTCMonth(date.getUTCMonth() + offset)
  const value = date.toISOString().slice(0, 7)
  if (value >= '1900-01' && value <= '9998-12') month.value = value
}
async function load(requestedPage = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; events.value = []; page.value = requestedPage; count.value = null; next.value = false
  try {
    const { data } = await api.get('calendar/', { params: { ...range.value, page: requestedPage, page_size: 100 } })
    if (current === sequence) { events.value = data.results; count.value = data.count; next.value = Boolean(data.next) }
  } catch (failure) { if (current === sequence) error.value = workflowError(failure) }
  finally { if (current === sequence) loading.value = false }
}
async function schedules(requestedPage = 1) {
  if (!canEdit.value || disposed) return
  const current = ++scheduleSequence; schedulesLoading.value = true; scheduleError.value = ''
  try {
    const { data } = await api.get('schedules/', { params: { page: requestedPage } })
    if (current === scheduleSequence) { existing.value = data.results; schedulePage.value = requestedPage; scheduleNext.value = Boolean(data.next) }
  } catch (failure) { if (current === scheduleSequence) scheduleError.value = workflowError(failure) }
  finally { if (current === scheduleSequence) schedulesLoading.value = false }
}
function edit(schedule) { chosenSchedule.value = schedule.id; Object.assign(form, schedule, { project: String(schedule.project), end_date: schedule.end_date || '', starts_time: schedule.starts_time.slice(0, 5) }); notice.value = ''; scheduleError.value = '' }
function resetSchedule() { chosenSchedule.value = null; Object.assign(form, defaults()); notice.value = ''; scheduleError.value = '' }
async function save() {
  if (busy.value || !canEdit.value) return
  busy.value = true; scheduleError.value = ''; notice.value = ''
  const payload = { project: Number(form.project), frequency: form.frequency, interval: Number(form.interval), start_date: form.start_date, end_date: form.end_date || null, day_of_week: form.frequency === 'weekly' ? Number(form.day_of_week) : null, day_of_month: form.frequency === 'monthly' ? Number(form.day_of_month) : null, starts_time: form.starts_time, timezone: form.timezone, reminder_hours: Number(form.reminder_hours), enabled: form.enabled ?? true }
  try {
    const { data } = chosenSchedule.value ? await api.patch(`schedules/${chosenSchedule.value}/`, payload) : await api.post('schedules/', payload)
    if (disposed) return
    chosenSchedule.value = data.id; notice.value = 'تم حفظ الجدول. المواعيد المخططة تظهر قبل توليد المجلدات.'; await schedules(); if (!disposed && validMonth.value) await load()
  } catch (failure) { if (!disposed) scheduleError.value = failure.response?.status === 400 ? 'تعذر حفظ الجدول. تحقق من المشروع المتكرر والتواريخ وحقول التكرار.' : workflowError(failure) }
  finally { busy.value = false }
}
async function generate() {
  if (busy.value || !canEdit.value || !chosenSchedule.value || !validMonth.value) return
  busy.value = true; scheduleError.value = ''; notice.value = ''
  try {
    const { data } = await api.post(`schedules/${chosenSchedule.value}/generate/`, range.value)
    if (disposed) return
    notice.value = `تم توليد أو ربط ${data.created_or_adopted.length} مجلد. المواعيد السابقة محفوظة.`; await load()
  } catch (failure) { if (!disposed) scheduleError.value = workflowError(failure) }
  finally { busy.value = false }
}
watch(month, () => {
  if (validMonth.value) load()
  else { sequence++; events.value = []; count.value = null; next.value = false; loading.value = false; error.value = 'اختر شهرًا صحيحًا بين يناير 1900 وديسمبر 9998.' }
}, { immediate: true })
onBeforeUnmount(() => { disposed = true; sequence++; scheduleSequence++ })
</script>
<template>
  <section class="calendar-view" :class="{ 'is-viewer': !canEdit }" dir="rtl" lang="ar">
    <header class="calendar-heading"><h1>التقويم</h1><div class="calendar-month-nav"><button type="button" aria-label="الشهر السابق" :disabled="busy || !validMonth || month === '1900-01'" @click="moveMonth(-1)"><span aria-hidden="true">›</span></button><label class="calendar-month-label"><span>{{ monthLabel }}</span><input v-model="month" type="month" min="1900-01" max="9998-12" required :disabled="busy" aria-label="الشهر" /></label><button type="button" aria-label="الشهر القادم" :disabled="busy || !validMonth || month === '9998-12'" @click="moveMonth(1)"><span aria-hidden="true">‹</span></button></div><span class="calendar-muted calendar-timezone">التوقيت: طابا</span></header>
    <ul class="calendar-legend" aria-label="أنواع المواعيد"><li v-for="(label, kind) in kinds" :key="kind" :class="`calendar-kind-${kind}`"><svg v-if="kind.endsWith('deadline')" class="calendar-flag" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M3 2v12h1V9h8L10 6l2-4z" /></svg><span v-else class="calendar-dot" />{{ label }}</li></ul>
    <div v-if="loading" class="calendar-state" role="status"><span class="calendar-loading-line" />جارٍ تحميل التقويم…</div>
    <div v-else-if="error" class="calendar-state calendar-error" role="alert"><h2>تعذر عرض التقويم</h2><p>{{ error }}</p><button class="mams-button" @click="validMonth && load(page)">إعادة المحاولة</button></div>
    <template v-else>
      <div class="calendar-grid" :style="{ '--calendar-weeks': cells.length / 7 }" aria-label="تقويم الشهر"><div class="calendar-weekdays"><div v-for="day in weekdays" :key="day">{{ day }}</div></div><div class="calendar-days"><article v-for="cell in cells" :key="cell.key" class="calendar-day" :class="{ 'is-outside': !cell.current, 'is-today': cell.current && cell.key === today }" :aria-label="cell.key"><time class="calendar-day-number" :datetime="cell.key" :aria-current="cell.current && cell.key === today ? 'date' : undefined">{{ cell.day }}</time><div v-if="cell.current" class="calendar-day-events" :tabindex="(grouped.get(cell.key) || []).length ? 0 : undefined" :aria-label="`مواعيد ${cell.key}`"><RouterLink v-for="event in grouped.get(cell.key) || []" :key="event.id" class="calendar-event" :class="[`calendar-kind-${event.kind}`, { 'is-skipped': event.state === 'skipped' }]" :title="eventLabel(event)" :aria-label="eventLabel(event)" :to="{ path: `/projects/${event.project}/workflow`, query: event.occurrence ? { occurrence: event.occurrence } : {} }"><svg v-if="event.kind.endsWith('deadline')" class="calendar-flag" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M3 2v12h1V9h8L10 6l2-4z" /></svg><span v-else class="calendar-dot" /><time :datetime="event.at" dir="ltr">{{ clock(event) }}</time><span class="calendar-event-title">{{ event.title }}</span><span v-if="event.state === 'skipped'" class="calendar-skipped-label">تم تخطي المجلد</span></RouterLink></div></article></div></div>
      <p v-if="!events.length" class="calendar-empty" role="status">{{ count === 0 ? 'لا توجد مواعيد في الشهر المحدد.' : 'لا توجد مواعيد في هذه الصفحة.' }}</p>
      <nav class="calendar-pagination" aria-label="صفحات التقويم"><p>يعرض هذا العرض {{ number(events.length) }} حدث من {{ number(count) }}. الصفحة {{ number(page) }} من {{ number(pageCount) }}<small v-if="next || page > 1">الشبكة تعرض مواعيد صفحة النتائج الحالية؛ استخدم الصفحات لعرض الباقي.</small></p><div><button class="mams-button" :disabled="busy || page <= 1" @click="load(page - 1)">السابق</button><button class="mams-button" :disabled="busy || !next" @click="load(page + 1)">التالي</button></div></nav>
    </template>
    <details v-if="canEdit" class="calendar-schedules">
      <summary>جدولة المجلدات المتكررة <span>للمحرر والمدير فقط</span></summary>
      <div class="calendar-schedule-toolbar">
        <button class="secondary" type="button" :disabled="schedulesLoading || busy" @click="schedules()">تحميل الجداول</button>
        <span v-if="chosenSchedule" class="calendar-muted">تعديل الجدول رقم {{ number(chosenSchedule) }}</span>
        <nav v-if="schedulePage > 1 || scheduleNext" class="calendar-schedule-pages" aria-label="صفحات الجداول">
          <button class="secondary" type="button" :disabled="schedulesLoading || busy || schedulePage <= 1" @click="schedules(schedulePage - 1)">جداول سابقة</button>
          <button class="secondary" type="button" :disabled="schedulesLoading || busy || !scheduleNext" @click="schedules(schedulePage + 1)">جداول تالية</button>
        </nav>
      </div>
      <p v-if="schedulesLoading" role="status" class="calendar-muted">جارٍ تحميل الجداول…</p>
      <ul v-if="existing.length" class="calendar-schedule-list"><li v-for="schedule in existing" :key="schedule.id"><button type="button" :disabled="busy" :aria-pressed="chosenSchedule === schedule.id" @click="edit(schedule)">{{ schedule.project_name || 'جدول متكرر' }} · {{ schedule.enabled ? 'مفعّل' : 'متوقف' }}</button></li></ul>
      <p v-if="scheduleError" class="calendar-error" role="alert">{{ scheduleError }}</p>
      <p v-if="notice" class="calendar-success" role="status">{{ notice }}</p>
      <form class="calendar-schedule-form" aria-label="جدولة مجلد" @submit.prevent="save">
        <fieldset :disabled="busy">
          <div class="calendar-schedule-row">
            <div class="calendar-project-field"><LibraryLookup v-model="form.project" kind="project" label="المشروع المتكرر" /><p v-if="chosenSchedule" class="calendar-muted">{{ existing.find(item => item.id === chosenSchedule)?.project_name || `المشروع رقم ${form.project}` }}</p></div>
            <div class="calendar-frequency-field">
              <div class="field"><span id="calendar-frequency-label">التكرار</span>
                <div class="calendar-frequency-options" role="radiogroup" aria-labelledby="calendar-frequency-label">
                  <label v-for="(label, value) in { weekly: 'أسبوعي', monthly: 'شهري', custom: 'كل عدد من الأيام' }" :key="value" class="calendar-frequency-option"><input v-model="form.frequency" name="schedule-frequency" type="radio" :value="value" /><span>{{ label }}</span></label>
                </div>
              </div>
              <label class="calendar-interval">كل <input v-model="form.interval" type="number" min="1" max="10000" required aria-label="فاصل التكرار" />{{ { weekly: 'أسبوع', monthly: 'شهر', custom: 'يوم' }[form.frequency] }}</label>
            </div>
            <label v-if="form.frequency === 'weekly'" class="field">يوم الأسبوع<select v-model="form.day_of_week"><option v-for="(label, index) in weekdays" :key="index" :value="index">{{ label }}</option></select></label>
            <label v-else-if="form.frequency === 'monthly'" class="field">يوم الشهر<input v-model="form.day_of_month" type="number" min="1" max="31" required /></label>
            <p v-else class="calendar-custom-help calendar-muted">يتكرر من تاريخ البداية كل {{ form.interval || '…' }} يوم.</p>
          </div>
          <div class="calendar-schedule-row">
            <label class="field">بداية الجدول<input v-model="form.start_date" type="date" required /></label>
            <label class="field">نهاية الجدول (اختياري)<input v-model="form.end_date" type="date" /></label>
            <label class="field">وقت المجلد<input v-model="form.starts_time" type="time" required /></label>
          </div>
          <div class="calendar-schedule-row">
            <label class="field">المنطقة الزمنية<input v-model="form.timezone" required dir="ltr" /></label>
            <label class="field">التذكير قبل الموعد بالساعات<input v-model="form.reminder_hours" type="number" min="0" max="8760" required /></label>
            <label class="calendar-enabled"><span>تفعيل الجدول</span><input v-model="form.enabled" type="checkbox" role="switch" /><span class="calendar-toggle" aria-hidden="true" /></label>
          </div>
          <div class="calendar-schedule-footer">
            <p class="calendar-muted">الموعد المتوقع مشتق من الجدول ويصبح مجلدًا فعليًا عند التوليد.<br />تغيير الجدول لا يغيّر المجلدات السابقة.</p>
            <div class="calendar-schedule-actions"><button class="primary" :disabled="busy || !form.project">حفظ الجدول</button><button class="secondary" type="button" :disabled="busy || !chosenSchedule || !validMonth" @click="generate">توليد مجلدات الشهر المعروض</button><button v-if="chosenSchedule" class="secondary" type="button" :disabled="busy" @click="resetSchedule">إعداد جدول آخر</button></div>
          </div>
        </fieldset>
      </form>
    </details>
  </section>
</template>
