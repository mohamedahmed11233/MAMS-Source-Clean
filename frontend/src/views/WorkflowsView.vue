<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { workflowError } from '../services/workflow'
import AppIcon from '../components/AppIcon.vue'
import '../projects-list.css'
const route = useRoute(), router = useRouter(), auth = useAuthStore()
const projects = ref([]), loading = ref(false), error = ref(''), busy = ref(false), next = ref(false), previous = ref(false)
const count = ref(null), showCreate = ref(false), createError = ref(''), createButton = ref(null), nameInput = ref(null)
const form = reactive({ name: '', project_type: 'ongoing', is_sensitive: false })
const canEdit = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
const types = { recurring_occasion: 'مشروع متكرر', ongoing: 'مشروع مستمر', one_time: 'مشروع لمرة واحدة' }
const icons = { recurring_occasion: 'M5 5h14v14H5z M5 9h14 M8 3v4 M16 3v4 M9 14h6 M12 11l3 3-3 3', ongoing: 'M19 8a8 8 0 0 0-13-2L3 9 M3 4v5h5 M5 16a8 8 0 0 0 13 2l3-3 M16 15h5v5', one_time: 'M4 5h16v14H4z M4 9h16 M8 5l3 4 M14 5l3 4 M10 12l5 2-5 2z' }
const number = value => Number(value).toLocaleString('ar-EG')
// Projects uses the existing fixed PageNumberPagination contract (50/page).
const range = computed(() => {
  if (count.value === null) return ''
  if (!projects.value.length) return `عرض ${number(0)} من ${number(count.value)}`
  const start = (Number(route.query.page || 1) - 1) * 50 + 1
  return `عرض ${number(start)}–${number(start + projects.value.length - 1)} من ${number(count.value)}`
})
let sequence = 0, disposed = false
async function load() {
  const current = ++sequence; loading.value = true; error.value = ''; projects.value = []; count.value = null; next.value = false; previous.value = false
  try {
    const { data } = await api.get('projects/', { params: { page: route.query.page || 1 } })
    if (sequence === current) { projects.value = data.results; count.value = data.count; next.value = Boolean(data.next); previous.value = Boolean(data.previous) }
  } catch (failure) { if (sequence === current) error.value = workflowError(failure) }
  finally { if (sequence === current) loading.value = false }
}
async function create() {
  if (busy.value || !canEdit.value) return
  busy.value = true; createError.value = ''
  try { const { data } = await api.post('projects/', { ...form, is_sensitive: auth.isAdministrator && form.is_sensitive }); if (!disposed) await router.push(`/projects/${data.id}/workflow`) }
  catch (failure) { if (!disposed) createError.value = workflowError(failure) }
  finally { busy.value = false }
}
async function toggleCreate() { showCreate.value = !showCreate.value; createError.value = ''; await nextTick(); if (showCreate.value) nameInput.value?.focus(); else createButton.value?.focus() }
function turn(offset) { if (!loading.value && !busy.value) router.push({ path: route.path, query: { page: String(Number(route.query.page || 1) + offset) } }) }
watch(() => route.query.page, load, { immediate: true })
onBeforeUnmount(() => { disposed = true; sequence++ })
</script>
<template>
  <section class="projects-list" dir="rtl" lang="ar">
    <header class="projects-heading"><div><h1>المشاريع</h1><span v-if="count !== null" class="projects-count">{{ number(count) }} مشروع</span></div><button v-if="canEdit" ref="createButton" class="mams-button mams-button-primary" :aria-expanded="showCreate" aria-controls="project-create-form" :disabled="busy" @click="toggleCreate"><AppIcon name="add" />مشروع جديد</button></header>
    <form v-if="canEdit" v-show="showCreate" id="project-create-form" class="projects-create" aria-label="مشروع جديد" @submit.prevent="create" @keydown.esc.prevent="!busy && toggleCreate()"><h2>مشروع جديد</h2><div class="projects-create-fields"><label>اسم المشروع<input ref="nameInput" v-model="form.name" required maxlength="200" :disabled="busy" /></label><label>نوع المشروع<select v-model="form.project_type" :disabled="busy"><option v-for="(label, value) in types" :key="value" :value="value">{{ label }}</option></select></label></div><label v-if="auth.isAdministrator" class="projects-sensitive"><input v-model="form.is_sensitive" :disabled="busy" type="checkbox" />مشروع حساس</label><p v-if="createError" class="projects-error" role="alert">{{ createError }}</p><div class="projects-actions"><button class="mams-button mams-button-primary" :disabled="busy">{{ busy ? 'جارٍ الإنشاء…' : 'إنشاء المشروع' }}</button><button class="mams-button" type="button" :disabled="busy" @click="toggleCreate">إلغاء</button></div></form>
    <div v-if="loading" class="projects-state" role="status"><span class="projects-loading-line" />جارٍ تحميل المشاريع…</div>
    <div v-else-if="error" role="alert" class="projects-state projects-error"><h2>تعذر تحميل المشاريع</h2><p>{{ error }}</p><button class="mams-button" @click="load">إعادة المحاولة</button></div>
    <template v-else>
      <div v-if="!projects.length" class="projects-state"><AppIcon name="movie_creation" /><h2>لا توجد مشاريع متاحة</h2><p>{{ canEdit ? 'ابدأ بإنشاء مشروع جديد.' : 'ستظهر هنا المشاريع المسموح لك بعرضها.' }}</p></div>
      <ul v-else class="projects-grid"><li v-for="project in projects" :key="project.id"><RouterLink :to="`/projects/${project.id}/workflow`" class="projects-card"><div class="projects-card-heading"><svg class="projects-type-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path :d="icons[project.project_type] || icons.one_time" /></svg><h2 :title="project.name" dir="auto">{{ project.name }}</h2><svg v-if="project.is_sensitive" class="projects-lock" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" role="img" aria-label="مشروع حساس"><path d="M6 10h12v11H6z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3" /></svg></div><div class="projects-card-meta"><span class="projects-type">{{ types[project.project_type] }}</span><span class="projects-status" :class="{ 'is-active': project.status === 'active' }">{{ project.status === 'archived' ? 'مؤرشف' : 'نشط' }}</span></div></RouterLink></li></ul>
      <nav class="projects-pagination" aria-label="صفحات المشروعات"><span>{{ range }}</span><div class="projects-actions"><button class="mams-button" :disabled="busy || !previous" @click="turn(-1)">السابق</button><button class="mams-button" :disabled="busy || !next" @click="turn(1)">التالي</button></div></nav>
    </template>
  </section>
</template>
