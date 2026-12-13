<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useWorkflowStore } from '../stores/workflow'
import { api } from '../services/api'
import { productionLabels, dateLabel, workflowError } from '../services/workflow'
import ProjectWorkflowPanels from '../components/ProjectWorkflowPanels.vue'
import ProjectMediaTab from '../components/ProjectMediaTab.vue'
import ProjectAssignmentsTab from '../components/ProjectAssignmentsTab.vue'
import AppIcon from '../components/AppIcon.vue'
import '../project-details.css'
const route = useRoute(), router = useRouter(), auth = useAuthStore(), workflow = useWorkflowStore()
const canEdit = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
const tabs = [['media', 'الوسائط'], ['versions', 'النسخ والمراجعات'], ['assignments', 'التكليفات'], ['delivery', 'التسليم'], ['activity', 'النشاط']]
const active = ref('versions'), occurrence = ref(''), production = ref('planned')
const occurrenceForm = reactive({ date: '', time: '', title: '', notes: '' })
const folderFormOpen = ref(false), folderSaving = ref(false), folderError = ref('')
const types = { recurring_occasion: 'مشروع متكرر', ongoing: 'مشروع مستمر', one_time: 'مشروع لمرة واحدة' }
const scope = computed(() => route.query.occurrence ? { occurrence: Number(route.query.occurrence) } : {})
const selectedOccurrence = computed(() => workflow.occurrences.find(item => String(item.id) === occurrence.value))
const folderName = computed(() => `${workflow.project?.name || ''} ${occurrenceForm.date}`.trim().slice(0, 200))
const finalAsset = computed(() => selectedOccurrence.value?.final_asset || workflow.summary?.latest_approved_version?.output_asset)
const editing = ref(false), confirmation = ref(''), projectBusy = ref(false), projectError = ref(''), projectMessage = ref('')
const edit = reactive({ name: '', description: '', deadline: '' })
let originalDeadline = '', screenSequence = 0
function localTime(value) { if (!value) return ''; const date = new Date(value); return new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16) }
watch(() => [route.params.id, route.query], () => {
  screenSequence++; occurrence.value = String(route.query.occurrence || ''); editing.value = false; confirmation.value = ''; projectError.value = ''; projectMessage.value = ''; workflow.actionError = ''; workflow.load(route.params.id, route.query)
}, { immediate: true })
watch([() => route.params.id, () => route.query.occurrence, () => route.query.tab], () => {
  active.value = ['media', 'delivery'].includes(route.query.tab) ? route.query.tab : 'versions'
}, { immediate: true })
watch(() => route.params.id, () => { folderFormOpen.value = false; folderError.value = '' })
watch(() => workflow.summary?.production_status, value => { production.value = value || 'planned' })
function folderRoute(id) {
  if (id && route.query.tab !== 'delivery') {
    return { name: 'folder-detail', params: { projectId: route.params.id, occurrenceId: id } }
  }
  const tab = route.query.tab === 'delivery' ? 'delivery' : 'media'
  return { path: route.path, query: { ...(id ? { occurrence: String(id), tab } : {}), ...(route.query.occ_page ? { occ_page: route.query.occ_page } : {}) } }
}
function openFolderForm() {
  Object.assign(occurrenceForm, { date: localTime(new Date()).slice(0, 10), title: '', time: '', notes: '' })
  folderError.value = ''
  folderFormOpen.value = true
}
function folderStage(folder) {
  if (folder.has_delivery) return 'تم التسليم'
  if (folder.state === 'skipped') return 'تم تخطيه'
  return productionLabels[folder.production_status] || productionLabels.planned
}
function page(key, offset) { router.push({ path: route.path, query: { ...route.query, [key]: String(Number(route.query[key] || 1) + offset) } }) }
function tabKey(event, index) {
  const direction = event.key === 'ArrowLeft' ? 1 : event.key === 'ArrowRight' ? -1 : 0
  const target = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : direction ? (index + direction + tabs.length) % tabs.length : null
  if (target === null) return
  event.preventDefault(); active.value = tabs[target][0]; document.getElementById(`project-tab-${active.value}`)?.focus()
}
async function createOccurrence() {
  if (!canEdit.value || folderSaving.value || !occurrenceForm.date) return
  const date = new Date(`${occurrenceForm.date}T${occurrenceForm.time || '00:00'}`)
  if (!Number.isFinite(date.getTime())) return
  const current = screenSequence
  folderSaving.value = true
  folderError.value = ''
  try {
    const { data } = await api.post('occurrences/', {
      project: Number(route.params.id), title: occurrenceForm.title.trim() || folderName.value,
      starts_at: date.toISOString(), ...(occurrenceForm.notes ? { notes: occurrenceForm.notes } : {}),
    })
    if (current !== screenSequence) return
    folderFormOpen.value = false
    await router.push({ name: 'folder-detail', params: { projectId: route.params.id, occurrenceId: data.id } })
  } catch (error) {
    if (current === screenSequence) folderError.value = workflowError(error)
  } finally { folderSaving.value = false }
}
function beginEdit() { const item = workflow.project; edit.name = item.name; edit.description = item.description || ''; originalDeadline = localTime(item.deadline); edit.deadline = originalDeadline; editing.value = true; projectError.value = '' }
async function projectAction(kind) {
  if (projectBusy.value || !canEdit.value) return
  const current = screenSequence, id = route.params.id
  projectBusy.value = true; projectError.value = ''; projectMessage.value = ''
  try {
    if (kind === 'delete') await api.delete(`projects/${id}/`)
    else {
      const data = kind === 'edit' ? { name: edit.name, description: edit.description } : { status: workflow.project.status === 'archived' ? 'active' : 'archived' }
      if (kind === 'edit' && edit.deadline !== originalDeadline) {
        const date = edit.deadline ? new Date(edit.deadline) : null
        if (date && !Number.isFinite(date.getTime())) { projectError.value = 'أدخل موعدًا صحيحًا.'; return }
        data.deadline = date ? date.toISOString() : null
      }
      await api.patch(`projects/${id}/`, data)
    }
    if (current !== screenSequence) return
    confirmation.value = ''; editing.value = false
    if (kind === 'delete') await router.push('/workflows')
    else { projectMessage.value = 'تم حفظ بيانات المشروع.'; await workflow.load(id, route.query) }
  } catch (failure) { if (current === screenSequence) projectError.value = workflowError(failure) }
  finally { projectBusy.value = false }
}
onBeforeUnmount(() => { screenSequence++; workflow.clear() })
</script>

<template>
  <section class="project-details" dir="rtl" lang="ar">
    <div v-if="workflow.loading" role="status" class="project-card project-state project-loading"><span class="project-loading-line" />جارٍ تحميل المشروع…</div>
    <div v-if="workflow.error" role="alert" class="project-card project-state project-error"><h1>تعذر تحميل المشروع</h1><p>{{ workflow.error }}</p><button class="mams-button" @click="workflow.load(route.params.id, route.query)">إعادة المحاولة</button></div>
    <p v-if="workflow.actionError" role="alert" class="project-error">{{ workflow.actionError }}</p>
    <template v-if="workflow.project && !workflow.loading && !workflow.error">
      <header class="project-card project-header">
        <nav class="project-breadcrumb" aria-label="مسار التنقل"><RouterLink to="/workflows">المشاريع</RouterLink><span aria-hidden="true">‹</span><span dir="auto">{{ workflow.project.name }}</span></nav>
        <div class="project-toolbar">
          <div class="project-title"><h1 dir="auto">{{ workflow.project.name }}</h1><span class="project-badge">{{ types[workflow.project.project_type] }}</span><span class="project-badge" :class="workflow.project.status === 'archived' ? '' : 'is-approved'">{{ workflow.project.status === 'archived' ? 'مؤرشف' : 'نشط' }}</span><span v-if="workflow.project.is_sensitive" class="project-badge"><AppIcon name="lock" />حساس</span></div>
          <div v-if="canEdit" class="project-actions"><button class="mams-button" :disabled="projectBusy" @click="beginEdit">تعديل</button><button class="mams-button" :disabled="projectBusy" @click="confirmation = 'archive'">{{ workflow.project.status === 'archived' ? 'إلغاء الأرشفة' : 'أرشفة' }}</button><button class="mams-button project-danger" :disabled="projectBusy" @click="confirmation = 'delete'">حذف</button></div>
        </div>
        <div class="project-header-meta"><p class="project-muted" dir="auto">{{ workflow.project.description || 'لا يوجد وصف للمشروع.' }}</p><span v-if="workflow.project.deadline" class="project-badge"><AppIcon name="calendar_today" />الموعد النهائي: {{ dateLabel(workflow.project.deadline) }}</span><span v-if="!workflow.summary" class="project-muted">حالة الإنتاج: {{ productionLabels[workflow.project.production_status] }}</span></div>
        <form v-if="editing && canEdit" class="project-form" aria-label="تعديل المشروع" @submit.prevent="projectAction('edit')"><label>اسم المشروع<input v-model="edit.name" maxlength="200" required :disabled="projectBusy" /></label><label>الوصف<textarea v-model="edit.description" rows="2" :disabled="projectBusy" /></label><label>الموعد النهائي<input v-model="edit.deadline" type="datetime-local" :disabled="projectBusy" /><small class="project-muted">بتوقيت جهازك</small></label><div class="project-actions"><button class="mams-button mams-button-primary" :disabled="projectBusy">حفظ</button><button type="button" class="mams-button" :disabled="projectBusy" @click="editing = false">إلغاء</button></div></form>
        <div v-if="confirmation && canEdit" class="project-confirm" role="group" aria-label="تأكيد إجراء المشروع"><p>{{ confirmation === 'delete' ? 'نقل المشروع إلى سلة المحذوفات؟ لن تُحذف ملفات الوسائط الأصلية.' : 'تأكيد تغيير حالة أرشفة المشروع؟' }}</p><button class="mams-button" :disabled="projectBusy" @click="projectAction(confirmation)">تأكيد</button><button class="mams-button" :disabled="projectBusy" @click="confirmation = ''">رجوع</button></div>
        <p v-if="projectError" class="project-error" role="alert">{{ projectError }}</p><p v-if="projectMessage" class="project-feedback" role="status">{{ projectMessage }}</p>
      </header>
      <section v-if="canEdit || workflow.occurrences.length || scope.occurrence" class="project-card project-occurrence" aria-label="مجلدات المشروع">
        <div class="project-toolbar">
          <div class="project-actions">
            <h2>مجلدات المشروع</h2>
            <RouterLink v-if="scope.occurrence" :to="folderRoute()" class="mams-button">رجوع إلى المشروع</RouterLink>
            <RouterLink v-if="scope.occurrence && finalAsset" :to="`/assets/${finalAsset}`" class="mams-button">عرض المخرج النهائي</RouterLink>
          </div>
          <button v-if="canEdit && !folderFormOpen" type="button" class="mams-button mams-button-primary" @click="openFolderForm">مجلد جديد</button>
        </div>
        <form v-if="canEdit && folderFormOpen" class="project-form project-folder-form" aria-label="مجلد جديد" @submit.prevent="createOccurrence">
          <div class="project-form-columns">
            <label>التاريخ<input v-model="occurrenceForm.date" type="date" required :disabled="folderSaving" /></label>
            <label>اسم المجلد<input :value="occurrenceForm.title || folderName" maxlength="200" :disabled="folderSaving" @input="occurrenceForm.title = $event.target.value" /></label>
          </div>
          <details><summary>المزيد</summary><div class="project-form-columns">
            <label>الوقت (بتوقيت الجهاز)<input v-model="occurrenceForm.time" type="time" :disabled="folderSaving" /></label>
            <label>ملاحظات<textarea v-model="occurrenceForm.notes" rows="2" :disabled="folderSaving" /></label>
          </div></details>
          <p v-if="folderError" class="project-error" role="alert">{{ folderError }}</p>
          <div class="project-actions">
            <button class="mams-button mams-button-primary" :disabled="folderSaving">حفظ المجلد</button>
            <button type="button" class="mams-button" :disabled="folderSaving" @click="folderFormOpen = false">إلغاء</button>
          </div>
        </form>
        <p v-if="!workflow.occurrences.length" class="project-muted project-folder-empty">لا توجد مجلدات بعد.</p>
        <table v-else class="project-folder-table">
          <thead><tr><th scope="col">اسم المجلد</th><th scope="col">التاريخ</th><th scope="col">الملفات</th><th scope="col">المرحلة</th></tr></thead>
          <tbody>
            <tr v-for="folder in workflow.occurrences" :key="folder.id" :class="{ 'is-current': folder.id === scope.occurrence }">
              <td><RouterLink :to="folderRoute(folder.id)" :aria-current="folder.id === scope.occurrence ? 'location' : undefined" dir="auto">{{ folder.title }}</RouterLink></td>
              <td><time :datetime="folder.starts_at">{{ folder.starts_at ? new Date(folder.starts_at).toLocaleDateString('ar-EG') : '—' }}</time></td>
              <td>{{ folder.assets?.length ?? 0 }}</td>
              <td><span class="project-badge" :class="{ 'is-delivered': folder.has_delivery }">{{ folderStage(folder) }}</span></td>
            </tr>
          </tbody>
        </table>
        <nav v-if="workflow.pages.occurrences?.next || workflow.pages.occurrences?.previous" class="project-pagination" aria-label="صفحات المجلدات">
          <button class="mams-button" :disabled="!workflow.pages.occurrences.previous" @click="page('occ_page', -1)">السابق</button>
          <button class="mams-button" :disabled="!workflow.pages.occurrences.next" @click="page('occ_page', 1)">التالي</button>
        </nav>
      </section>
      <template v-if="workflow.summary">
        <div class="project-production"><span class="project-muted">حالة الإنتاج:</span><form v-if="canEdit" class="project-actions" aria-label="حالة الإنتاج" @submit.prevent="workflow.act(`projects/${route.params.id}/production/`, { ...scope, status: production, expected_status: workflow.summary.production_status })"><select v-model="production" aria-label="حالة الإنتاج الجديدة"><option v-for="(label, value) in productionLabels" :key="value" :value="value">{{ label }}</option></select><button class="mams-button" :disabled="workflow.busy">تحديث الإنتاج</button></form><span v-else>{{ productionLabels[workflow.summary.production_status] }}</span></div>
        <nav class="project-tabs" role="tablist" aria-label="تفاصيل المشروع"><button v-for="([key, label], index) in tabs" :id="`project-tab-${key}`" :key="key" type="button" role="tab" :aria-selected="active === key" :aria-controls="`project-panel-${key}`" :tabindex="active === key ? 0 : -1" @click="active = key" @keydown="tabKey($event, index)">{{ label }}</button></nav>
        <div v-if="active === 'media'" id="project-panel-media" role="tabpanel" aria-labelledby="project-tab-media">
          <ProjectMediaTab
            :key="`${route.params.id}-${occurrence}`"
            :project-id="Number(route.params.id)"
            :occurrence-id="scope.occurrence"
            :context-label="selectedOccurrence?.title || (scope.occurrence ? `مجلد رقم ${scope.occurrence}` : workflow.project.name)"
            :required-sensitive="workflow.project.is_sensitive"
            :can-edit="canEdit"
            @assets-loaded="ids => { if (selectedOccurrence) selectedOccurrence.assets = ids }"
          />
        </div>
        <ProjectWorkflowPanels
          :key="`${route.params.id}-${occurrence}`" :active="active" :project-id="Number(route.params.id)"
          :occurrence-id="scope.occurrence" :can-edit="canEdit" :required-sensitive="workflow.project.is_sensitive"
          :workflow="workflow" persist-versions @page="page"
        />
        <div v-if="active === 'assignments'" id="project-panel-assignments" role="tabpanel" aria-labelledby="project-tab-assignments"><ProjectAssignmentsTab :key="`${route.params.id}-${occurrence}`" :project-id="Number(route.params.id)" :occurrence-id="scope.occurrence" :can-edit="canEdit" /></div>
      </template>
    </template>
  </section>
</template>
