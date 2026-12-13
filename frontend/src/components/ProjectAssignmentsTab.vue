<script setup>
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { api } from '../services/api'
import { dateLabel, workflowError } from '../services/workflow'
const props = defineProps({ projectId: Number, occurrenceId: Number, canEdit: Boolean })
const rows = ref([]), users = ref([]), loading = ref(false), busy = ref(false), error = ref(''), userError = ref(''), message = ref(''), open = ref(false), page = ref(1), next = ref(false), previous = ref(false)
const form = reactive({ user: '', role: 'photographer', due_at: '', notes: '' })
let sequence = 0, disposed = false
function username(id) { const user = users.value.find(item => item.id === id); return user ? [user.first_name, user.last_name].filter(Boolean).join(' ') || user.username : `مستخدم رقم ${id}` }
async function load(number = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; rows.value = []
  try {
    const { data } = await api.get('assignments/', { params: { ...(props.occurrenceId ? { occurrence: props.occurrenceId } : { project: props.projectId }), page: number } })
    if (current === sequence) { rows.value = data.results; next.value = Boolean(data.next); previous.value = Boolean(data.previous); page.value = number }
  } catch (failure) { if (current === sequence) error.value = workflowError(failure) }
  finally { if (current === sequence) loading.value = false }
}
async function loadUsers() {
  if (!props.canEdit || disposed) return
  const current = sequence; userError.value = ''
  try {
    let number = 1, more = true; const all = []
    while (more) {
      const { data } = await api.get('assignees/', { params: { page: number++ } })
      if (current !== sequence) return
      all.push(...data.results); more = Boolean(data.next)
    }
    if (current === sequence) users.value = all
  } catch { if (current === sequence) userError.value = 'تعذر تحميل أسماء المستخدمين. تظهر أرقامهم مؤقتًا.' }
}
async function create() {
  if (busy.value || !props.canEdit || !form.user) return
  const current = sequence; busy.value = true; error.value = ''; message.value = ''
  const due = form.due_at ? new Date(form.due_at) : null
  if (due && !Number.isFinite(due.getTime())) { error.value = 'أدخل تاريخ استحقاق صحيحًا.'; busy.value = false; return }
  try {
    await api.post('assignments/', { ...(props.occurrenceId ? { occurrence: props.occurrenceId } : { project: props.projectId }), user: Number(form.user), role: form.role, due_at: due ? due.toISOString() : null, notes: form.notes })
    if (current === sequence) { open.value = false; form.user = ''; form.notes = ''; form.due_at = ''; message.value = 'تم حفظ التكليف.'; await load(); await loadUsers() }
  } catch (failure) { if (current === sequence) error.value = workflowError(failure) }
  finally { busy.value = false }
}
watch(() => [props.projectId, props.occurrenceId, props.canEdit], async () => { open.value = false; message.value = ''; users.value = []; await load(); await loadUsers() }, { immediate: true })
onBeforeUnmount(() => { disposed = true; sequence++ })
</script>
<template>
  <section aria-label="تكليفات المشروع">
    <div class="project-toolbar"><h2>التكليفات</h2><button v-if="canEdit" class="mams-button mams-button-primary" :disabled="busy" :aria-expanded="open" @click="open = !open">تكليف جديد</button></div>
    <p v-if="userError" class="project-error" role="alert">{{ userError }} <button class="mams-button" @click="loadUsers">إعادة المحاولة</button></p>
    <form v-if="open && canEdit" class="project-card project-form" aria-label="تكليف جديد" @submit.prevent="create"><label>المستخدم<select v-model="form.user" required :disabled="busy"><option value="">اختر مستخدمًا</option><option v-for="user in users" :key="user.id" :value="user.id">{{ username(user.id) }} · {{ user.username }}</option></select></label><label>الدور<select v-model="form.role" :disabled="busy"><option value="photographer">مصوّر</option><option value="editor">مونتير</option></select></label><label>تاريخ الاستحقاق<input v-model="form.due_at" type="datetime-local" :disabled="busy" /><small class="project-muted">اختياري، بتوقيت جهازك</small></label><label>ملاحظات<textarea v-model="form.notes" :disabled="busy" rows="2" /></label><div class="project-actions"><button class="mams-button mams-button-primary" :disabled="busy || !users.length">حفظ التكليف</button><button type="button" class="mams-button" :disabled="busy" @click="open = false">إلغاء</button></div></form>
    <p v-if="message" role="status" class="project-feedback">{{ message }}</p><p v-if="error" class="project-error" role="alert">{{ error }} <button class="mams-button" :disabled="busy" @click="load(page)">إعادة المحاولة</button></p>
    <div v-if="loading" role="status" class="project-card project-state">جارٍ تحميل التكليفات…</div>
    <template v-else-if="!error"><div class="project-card project-table-wrap"><table class="project-table"><thead><tr><th>المستخدم</th><th>الدور</th><th>تاريخ الاستحقاق</th><th>ملاحظات</th></tr></thead><tbody><tr v-for="item in rows" :key="item.id"><td>{{ username(item.user) }}</td><td>{{ item.role === 'photographer' ? 'مصوّر' : 'مونتير' }}</td><td>{{ dateLabel(item.due_at) }}</td><td class="project-notes" dir="auto">{{ item.notes || '—' }}</td></tr><tr v-if="!rows.length"><td colspan="4" class="project-state">لا توجد تكليفات بعد</td></tr></tbody></table></div><nav v-if="next || previous" class="project-pagination" aria-label="صفحات التكليفات"><button class="mams-button" :disabled="!previous" @click="load(page - 1)">السابق</button><button class="mams-button" :disabled="!next" @click="load(page + 1)">التالي</button></nav></template>
  </section>
</template>
