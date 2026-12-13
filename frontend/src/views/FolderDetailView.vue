<script setup>
import { computed, onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import FolderAssetViewer from '../components/FolderAssetViewer.vue'
import FolderConfirm from '../components/FolderConfirm.vue'
import FolderError from '../components/FolderError.vue'
import MediaUpload from '../components/MediaUpload.vue'
import ProjectWorkflowPanels from '../components/ProjectWorkflowPanels.vue'
import { api } from '../services/api'
import { runUploadPool } from '../services/contextUploads'
import { failedMedia, folderError, mediaDuration, mediaIcons, mediaSize, mediaTypes, pendingMedia, useFolderPolling } from '../services/folderPage'
import { dateLabel, productionLabels } from '../services/workflow'
import { useAuthStore } from '../stores/auth'
import '../project-details.css'
import '../folder-page.css'

const route = useRoute(), router = useRouter(), auth = useAuthStore()
const folderId = computed(() => Number(route.params.occurrenceId))
const projectId = computed(() => Number(route.params.projectId))
const folderPath = computed(() => `occurrences/${folderId.value}/`)
const projectPath = computed(() => `projects/${projectId.value}/`)
const tabs = [['files', 'الملفات'], ['versions', 'النسخ والفيديو النهائي'], ['delivery', 'التسليم'], ['activity', 'النشاط']]
const active = computed(() => tabs.some(([key]) => key === route.query.tab) ? route.query.tab : 'files')
const countLabels = { total: 'ملف', images: 'صورة', videos: 'فيديو', audio: 'صوت', project_files: 'ملف إنتاج', processing: 'جاري التجهيز', failed: 'تعذرت معالجته', restricted: 'حساس' }
const stages = Object.entries({ ...productionLabels, delivered: 'تم التسليم' })
const typeOptions = [['', 'الكل'], ['image', 'صور'], ['video', 'فيديو']]
const thumbFailed = ref({})
const selected = shallowRef(new Map())
const initialSources = shallowRef([])
const uploader = ref(null), resultsHeading = ref(null)
const displayedView = ref('grid')
const search = ref('')
const editing = ref(false), folderBusy = ref(false), mutationError = ref(null), edit = reactive({ title: '', starts_at: '', notes: '' })
const confirm = shallowRef(null), actionBusy = ref(false), actionResult = ref([]), announcement = ref('')
const retrying = ref(null), viewer = ref(null), viewerBusy = ref(false), viewerIssue = ref('')
const tabPages = reactive({ versions: 1, delivery: 1, activity: 1 })
const canEdit = computed(() => ['administrator', 'editor'].includes(auth.user?.role) && header.data?.can_edit_assets === true)
const queryString = value => typeof value === 'string' ? value : ''
const positivePage = value => /^\d{1,8}$/.test(String(value)) ? Math.max(1, Number(value)) : 1
const filters = computed(() => ({
  q: queryString(route.query.q).slice(0, 200),
  media_type: ['image', 'video'].includes(route.query.media_type) ? route.query.media_type : '',
  ordering: ['newest', 'oldest', 'filename', 'relevance'].includes(route.query.ordering) ? route.query.ordering : 'newest',
  page: positivePage(route.query.page),
  page_size: route.query.page_size === '48' ? 48 : 24,
}))
let screen = 0, searchTimer, renderedPageKey = '', viewerFetch = 0, viewerOpener = null
let originalFolderStart = ''

// Every resource owns its own last value, error and request identity.
function resource() {
  const state = reactive({ data: null, loading: false, error: null })
  let sequence = 0
  return Object.assign(state, {
    reset() { sequence++; state.data = null; state.loading = false; state.error = null },
    async load(path, params, { quiet = false } = {}) {
      const id = ++sequence
      if (!quiet) { state.loading = true; state.error = null }
      try {
        const { data } = await api.get(path, { params })
        if (id !== sequence) return null
        state.data = data
        state.error = null
        return data
      } catch (failure) {
        if (id !== sequence) return null
        if (quiet) throw failure
        state.error = folderError(failure, path)
        return null
      } finally { if (id === sequence) state.loading = false }
    },
  })
}
const header = resource(), project = resource(), counts = resource(), files = resource()
const workflowSummary = resource(), versions = resource(), deliveries = resource(), activities = resource()
const siblingIssue = ref(null), siblingBusy = ref(false), siblings = ref([]), siblingPage = ref(1), siblingMore = ref(true)
const siblingIndex = computed(() => siblings.value.findIndex(item => item.id === folderId.value))
const assets = computed(() => files.data?.results || [])
const filePageCount = computed(() => Math.max(1, Math.ceil((files.data?.count || 0) / filters.value.page_size)))
const currentStage = computed(() => stages.findIndex(([key]) => key === (header.data?.has_delivery ? 'delivered' : header.data?.production_status)))

const loadHeader = () => header.load(folderPath.value, { project: projectId.value, summary: 1 })
const loadProject = () => project.load(projectPath.value)
const loadCounts = () => counts.load(`${folderPath.value}asset-counts/`, { project: projectId.value })
const pageKey = () => JSON.stringify([projectId.value, folderId.value, filters.value])
function listParams(page = filters.value.page) {
  const { q, media_type, ordering, page_size } = filters.value
  return { occurrence: folderId.value, project: projectId.value, ...(q ? { q } : {}), ...(media_type ? { media_type } : {}), ordering, page, page_size }
}
async function loadFiles(quiet = false) {
  if (quiet && (files.loading || files.error || active.value !== 'files')) return null
  const key = pageKey()
  let data = await files.load('assets/', listParams(), { quiet })
  if (data && key === pageKey()) renderedPageKey = key
  if (!quiet && !data && key === pageKey() && files.error?.status === 404 && filters.value.page > 1 && header.data) {
    const firstPage = await files.load('assets/', listParams(1))
    if (firstPage && key === pageKey()) {
      data = firstPage
      renderedPageKey = JSON.stringify([projectId.value, folderId.value, { ...filters.value, page: 1 }])
      await setQuery({ page: '' })
    }
  }
  return data
}
function setQuery(values) {
  const query = { ...route.query }
  for (const [key, value] of Object.entries(values)) (value === '' || value == null) ? delete query[key] : (query[key] = String(value))
  return router.replace({ query })
}
function changeFilter(key, value) {
  clearTimeout(searchTimer)
  setQuery({ [key]: value, q: key === 'q' ? value : search.value.trim(), ...(key === 'ordering' && value === 'newest' ? { ordering: '' } : {}), page: '' })
}
function searchLater() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => changeFilter('q', search.value.trim()), 280)
}

async function loadSiblings({ untilCurrent = false } = {}) {
  if (siblingBusy.value || !siblingMore.value) return
  const current = screen
  siblingBusy.value = true; siblingIssue.value = null
  try {
    do {
      const { data } = await api.get('occurrences/', { params: { project: projectId.value, summary: 1, page: siblingPage.value } })
      if (current !== screen) return
      siblings.value = [...siblings.value, ...data.results]
      siblingMore.value = Boolean(data.next)
      siblingPage.value++
    } while (untilCurrent && siblingMore.value && siblingIndex.value < 0)
  } catch (error) {
    if (current === screen) siblingIssue.value = folderError(error, 'occurrences/')
  } finally { if (current === screen) siblingBusy.value = false }
}
function jumpFolder(id) {
  if (!id || Number(id) === folderId.value) return
  router.push({ name: 'folder-detail', params: { projectId: projectId.value, occurrenceId: Number(id) } })
}
async function moveFolder(offset) {
  if (siblingIndex.value < 0) return
  const target = siblingIndex.value + offset
  if (target >= siblings.value.length && siblingMore.value) await loadSiblings()
  if (siblings.value[target]) jumpFolder(siblings.value[target].id)
}

function reloadAfterLinks() {
  filesPoll.restart()
  loadFiles()
  loadCounts()
  // The switcher uses the same direct-link totals and can keep its place.
  loadHeader().then(data => {
    if (!data) return
    const current = siblings.value.findIndex(row => row.id === data.id)
    if (current >= 0) siblings.value[current] = data
  })
}
const filesPoll = useFolderPolling(
  () => active.value === 'files' && !viewer.value && !files.loading && !files.error && assets.value.some(pendingMedia) ? [folderId.value] : [],
  async (_, isCurrent) => {
    const pending = new Set(assets.value.filter(pendingMedia).map(asset => asset.id))
    if (!isCurrent()) return
    const updated = await loadFiles(true)
    if (isCurrent() && updated?.results.some(asset => pending.has(asset.id) && !pendingMedia(asset))) {
      await loadCounts()
    }
  },
)
function loadTab(key) {
  const params = { project: projectId.value, occurrence: folderId.value, page: tabPages[key] }
  if (key === 'versions') return versions.load('versions/', params)
  if (key === 'delivery') return deliveries.load('deliveries/', params)
  if (key === 'activity') return activities.load('workflow-activities/', params)
}
const loadWorkflowSummary = () => workflowSummary.load(`${projectPath.value}workflow/`, { occurrence: folderId.value })
const panel = computed(() => ({ versions, delivery: deliveries, activity: activities })[active.value])
let workflowAction = 0
const workflow = reactive({
  busy: false, actionError: null,
  get summary() { return workflowSummary.data },
  get versions() { return versions.data?.results || [] },
  get deliveries() { return deliveries.data?.results || [] },
  get activities() { return activities.data?.results || [] },
  get pages() { return { versions: versions.data, deliveries: deliveries.data, activities: activities.data } },
  async act(path, data) {
    if (this.busy || !canEdit.value) return false
    const current = screen, action = ++workflowAction
    this.busy = true; this.actionError = null
    try {
      await api.post(path, data)
      if (current !== screen) return false
      await Promise.all([loadTab(active.value), loadWorkflowSummary(), loadHeader()])
      return true
    } catch (error) {
      if (current === screen) {
        this.actionError = folderError(error, path)
        if (error.response?.status === 409) {
          loadTab(active.value)
          loadWorkflowSummary()
        }
      }
      return false
    } finally { if (action === workflowAction) this.busy = false }
  },
})
function changeTabPage(_, offset) {
  tabPages[active.value] += offset
  loadTab(active.value)
}

function chooseAsset(asset) {
  const copy = new Map(selected.value)
  if (copy.has(asset.id)) copy.delete(asset.id)
  else copy.set(asset.id, asset)
  selected.value = copy
}
function useAsSources() {
  if (!canEdit.value || !selected.value.size) return
  initialSources.value = [...selected.value.values()]
  setQuery({ tab: 'versions' })
}
function openPreview(asset, index) {
  viewerOpener = document.activeElement
  viewerIssue.value = ''
  viewer.value = { asset, index: (filters.value.page - 1) * filters.value.page_size + index, count: files.data.count }
}
const viewerNeighbors = computed(() => viewer.value ? assets.value.filter((_, index) => {
  const absolute = (filters.value.page - 1) * filters.value.page_size + index
  return Math.abs(viewer.value.index - absolute) === 1
}) : [])
function closePreview() {
  viewerFetch++
  viewer.value = null
  viewerBusy.value = false
}
function restoreViewerFocus() {
  if (viewerOpener?.isConnected) viewerOpener.focus()
  else resultsHeading.value?.focus()
  viewerOpener = null
}
async function movePreview(offset) {
  if (!viewer.value || viewerBusy.value) return
  const { index, count } = viewer.value, next = index + offset, size = filters.value.page_size
  if (next < 0 || next >= count) return
  const nextPage = Math.floor(next / size) + 1, current = ++viewerFetch, key = pageKey()
  viewerBusy.value = true; viewerIssue.value = ''
  try {
    if (nextPage === filters.value.page) {
      const asset = assets.value[next % size]
      if (asset) viewer.value = { asset, index: next, count }
      return
    }
    const { data } = await api.get('assets/', { params: listParams(nextPage) })
    if (current !== viewerFetch || key !== pageKey()) return
    const asset = data.results[next % size]
    if (!asset) { viewerIssue.value = 'الملف التالي غير متاح. حدّث النتائج.'; return }
    renderedPageKey = JSON.stringify([projectId.value, folderId.value, { ...filters.value, page: nextPage }])
    files.data = data
    viewer.value = { asset, index: next, count: data.count }
    await setQuery({ page: nextPage === 1 ? '' : nextPage })
  } catch (error) {
    if (current === viewerFetch) viewerIssue.value = folderError(error, 'assets/').message
  } finally { if (current === viewerFetch) viewerBusy.value = false }
}
function requestUnlink(asset = null) {
  if (!canEdit.value) return
  const items = asset ? [asset] : [...selected.value.values()]
  if (items.length) confirm.value = { kind: 'unlink', items }
}
async function confirmAction() {
  const choice = confirm.value, current = screen
  if (!choice || actionBusy.value || !canEdit.value) return
  actionBusy.value = true
  try {
    if (choice.kind === 'delete') {
      await api.delete(folderPath.value)
      if (current === screen) await router.push({ name: 'project-workflow', params: { id: projectId.value } })
      return
    }
    const prefix = folderPath.value
    const results = []
    await runUploadPool(choice.items, 3, () => current === screen, async asset => {
      const path = `${prefix}asset-links/${asset.id}/`
      try { await api.delete(path); results.push({ asset }) }
      catch (error) { results.push({ asset, error: folderError(error, path) }) }
    })
    if (current !== screen) return
    const ids = new Set(results.filter(item => !item.error).map(item => item.asset.id))
    selected.value = new Map([...selected.value].filter(([id]) => !ids.has(id)))
    if (ids.has(viewer.value?.asset.id)) closePreview()
    actionResult.value = results
    confirm.value = null
    if (ids.size) reloadAfterLinks()
  } catch (error) {
    if (current === screen) mutationError.value = folderError(error, folderPath.value)
    confirm.value = null
  } finally { if (current === screen) actionBusy.value = false }
}
function startEdit() {
  if (!canEdit.value) return
  const date = new Date(header.data.starts_at)
  Object.assign(edit, { title: header.data.title, starts_at: new Date(date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16), notes: header.data.notes || '' })
  originalFolderStart = edit.starts_at
  editing.value = true; mutationError.value = null
}
async function saveFolder() {
  if (!canEdit.value || folderBusy.value) return
  const date = new Date(edit.starts_at)
  if (!edit.title.trim() || !Number.isFinite(date.getTime())) return
  const current = screen
  folderBusy.value = true; mutationError.value = null
  try {
    await api.patch(folderPath.value, {
      title: edit.title.trim(), notes: edit.notes,
      ...(originalFolderStart !== edit.starts_at ? { starts_at: date.toISOString() } : {}),
    })
    if (current !== screen) return
    editing.value = false; announcement.value = 'تم حفظ بيانات المجلد.'
    await loadHeader()
    if (current !== screen) return
    siblings.value = []; siblingPage.value = 1; siblingMore.value = true
    await loadSiblings({ untilCurrent: true })
  } catch (error) { if (current === screen) mutationError.value = folderError(error, folderPath.value) }
  finally { if (current === screen) folderBusy.value = false }
}
async function changeStage(value) {
  if (!canEdit.value || folderBusy.value || value === 'delivered') return
  const current = screen, path = `${projectPath.value}production/`
  folderBusy.value = true; mutationError.value = null
  try {
    await api.post(path, { occurrence: folderId.value, expected_status: header.data.production_status, status: value })
    if (current === screen) await loadHeader()
  } catch (error) {
    if (current !== screen) return
    mutationError.value = folderError(error, path)
    if (error.response?.status === 409) await loadHeader()
  } finally { if (current === screen) folderBusy.value = false }
}
async function retryMedia(asset) {
  if (!canEdit.value || retrying.value) return
  const current = screen, path = `assets/${asset.id}/process/`
  retrying.value = asset.id; mutationError.value = null
  try {
    await api.post(path)
    if (current !== screen) return
    filesPoll.restart()
    await Promise.all([loadFiles(), loadCounts()])
  } catch (error) { if (current === screen) mutationError.value = folderError(error, path) }
  finally { if (current === screen) retrying.value = null }
}

function retryMutation() {
  mutationError.value = null
  loadHeader()
  if (active.value === 'files') { loadFiles(); loadCounts() }
}
watch([projectId, folderId], () => {
  screen++; workflowAction++; closePreview(); clearTimeout(searchTimer)
  for (const item of [header, project, counts, files, workflowSummary, versions, deliveries, activities]) item.reset()
  selected.value = new Map(); initialSources.value = []; thumbFailed.value = {}; renderedPageKey = ''
  Object.assign(tabPages, { versions: 1, delivery: 1, activity: 1 })
  Object.assign(workflow, { busy: false, actionError: null })
  siblings.value = []; siblingPage.value = 1; siblingMore.value = true; siblingBusy.value = false
  mutationError.value = null; editing.value = false; confirm.value = null; actionResult.value = []
  actionBusy.value = false; folderBusy.value = false; retrying.value = null; announcement.value = ''
  filesPoll.restart()
  loadProject()
  loadHeader()
  loadCounts()
  loadSiblings().then(() => {
    if (header.data && siblingIndex.value < 0) loadSiblings({ untilCurrent: true })
  })
}, { immediate: true })
watch(() => filters.value.q, value => { search.value = value }, { immediate: true })
watch([pageKey, active], ([key, tab], old) => {
  if (tab !== 'files') {
    if (tab !== old?.[1] || !panel.value?.data) loadTab(tab)
    if (['versions', 'delivery'].includes(tab) && !workflowSummary.data && !workflowSummary.loading) loadWorkflowSummary()
  } else if (key !== renderedPageKey) {
    filesPoll.restart()
    loadFiles()
  }
}, { immediate: true })
watch(() => header.data?.id, id => {
  if (id && siblingIndex.value < 0) loadSiblings({ untilCurrent: true })
  if (id && active.value !== 'files' && !panel.value?.data && !panel.value?.loading) loadTab(active.value)
})
onBeforeUnmount(() => {
  screen++; workflowAction++; viewerFetch++; clearTimeout(searchTimer)
  for (const item of [header, project, counts, files, workflowSummary, versions, deliveries, activities]) item.reset()
})
</script>

<template>
  <section class="project-details folder-page" dir="rtl" lang="ar">
    <nav class="project-breadcrumb" aria-label="مسار التنقل">
      <RouterLink to="/workflows">المشاريع</RouterLink><span aria-hidden="true">‹</span>
      <RouterLink :to="{ name: 'project-workflow', params: { id: projectId } }">{{ project.data?.name || 'المشروع' }}</RouterLink><span aria-hidden="true">‹</span>
      <span aria-current="page">{{ header.data?.title || 'المجلد' }}</span>
    </nav>

    <header class="folder-header project-card">
      <FolderError v-if="header.error" :issue="header.error" @retry="loadHeader" />
      <div v-else-if="!header.data" class="folder-skeleton folder-heading-skeleton" role="status" aria-label="جارٍ تحميل المجلد" />
      <template v-else>
        <div class="folder-heading">
          <div>
            <h1 dir="auto">{{ header.data.title }}</h1>
            <p class="project-muted"><time :datetime="header.data.starts_at">{{ dateLabel(header.data.starts_at) }}</time><span v-if="project.data?.is_sensitive"> · مشروع حساس</span></p>
          </div>
          <div class="folder-heading-actions">
            <div class="folder-switcher" aria-label="التنقل بين المجلدات">
              <button type="button" class="mams-button" aria-label="المجلد الأقدم" :disabled="siblingBusy || siblingIndex < 0 || (siblingIndex >= siblings.length - 1 && !siblingMore)" @click="moveFolder(1)">›</button>
              <select aria-label="اختيار مجلد من المشروع" :value="String(folderId)" @change="jumpFolder($event.target.value)">
                <option v-if="siblingIndex < 0" :value="String(folderId)">{{ header.data.title }} · {{ header.data.asset_count }}</option>
                <option v-for="item in siblings" :key="item.id" :value="String(item.id)">{{ item.title }} · {{ new Date(item.starts_at).toLocaleDateString('ar-EG') }} · {{ item.asset_count }} ملف</option>
              </select>
              <button type="button" class="mams-button" aria-label="المجلد الأحدث" :disabled="siblingBusy || siblingIndex <= 0" @click="moveFolder(-1)">‹</button>
            </div>
            <button v-if="siblingMore && siblingIndex >= 0" type="button" class="mams-button" :disabled="siblingBusy" @click="loadSiblings()">مجلدات أقدم</button>
            <button v-if="canEdit && uploader && active === 'files' && (!project.data.is_sensitive || auth.isAdministrator)" type="button" class="mams-button mams-button-primary" @click="uploader.chooseFiles()"><AppIcon name="cloud_upload" />رفع ملفات</button>
            <button v-if="canEdit && uploader && active === 'files' && (!project.data.is_sensitive || auth.isAdministrator)" type="button" class="mams-button" @click="uploader.chooseFolder()">اختيار مجلد</button>
            <details v-if="canEdit" class="folder-menu"><summary class="mams-button">المزيد</summary>
              <div><button type="button" class="mams-button" @click="startEdit">تعديل المجلد</button>
                <button type="button" class="mams-button folder-danger" @click="confirm = { kind: 'delete' }">نقل المجلد إلى السلة</button></div>
            </details>
          </div>
        </div>
        <FolderError v-if="siblingIssue" :issue="siblingIssue" @retry="loadSiblings({ untilCurrent: true })" />
        <FolderError v-if="project.error" :issue="project.error" @retry="loadProject" />
        <form v-if="editing && canEdit" class="folder-edit project-form" aria-label="تعديل المجلد" @submit.prevent="saveFolder">
          <div class="project-form-columns">
            <label>اسم المجلد<input v-model="edit.title" required maxlength="200" /></label>
            <label>التاريخ والوقت<input v-model="edit.starts_at" type="datetime-local" required /></label>
          </div>
          <label>ملاحظات<textarea v-model="edit.notes" rows="2" /></label>
          <div class="project-actions"><button type="submit" class="mams-button mams-button-primary" :disabled="folderBusy">حفظ</button>
            <button type="button" class="mams-button" @click="editing = false">إلغاء</button></div>
        </form>
        <ol class="folder-stages" aria-label="مرحلة المجلد">
          <li v-for="([key, label], index) in stages" :key="key" :class="{ 'is-past': index < currentStage, 'is-current': index === currentStage }">
            <button type="button" :aria-current="index === currentStage ? 'step' : undefined" :disabled="!canEdit || folderBusy || key === 'delivered' || header.data.production_status === key" @click="changeStage(key)">
              <span aria-hidden="true">{{ index < currentStage ? '✓' : (index + 1).toLocaleString('ar-EG') }}</span>{{ label }}
            </button>
          </li>
        </ol>
        <p v-if="header.data.state === 'skipped' && !header.data.has_delivery" class="project-muted">تم تخطي المجلد.</p>
      </template>
      <FolderError v-if="counts.error" :issue="counts.error" @retry="loadCounts" />
      <div v-else-if="counts.data" class="folder-counts" aria-label="عدادات المجلد">
        <span v-for="([key, label]) in Object.entries(countLabels)" v-show="['total', 'images', 'videos', 'processing'].includes(key) || counts.data[key] > 0" :key="key">{{ (counts.data[key] || 0).toLocaleString('ar-EG') }} {{ label }}</span>
      </div>
      <div v-else-if="counts.loading" class="folder-skeleton folder-count-skeleton" role="status" aria-label="جارٍ تحميل العدادات" />
    </header>

    <nav class="project-tabs folder-tabs" aria-label="أقسام المجلد" role="tablist">
      <button v-for="([key, label], index) in tabs" :id="`project-tab-${key}`" :key="key" type="button" role="tab"
        :aria-selected="active === key" :aria-controls="`project-panel-${key}`" :tabindex="active === key ? 0 : -1" @click="setQuery({ tab: key === 'files' ? '' : key })"
        @keydown.left.prevent="setQuery({ tab: tabs[(index + 1) % tabs.length][0] }); $event.currentTarget.parentElement.children[(index + 1) % tabs.length]?.focus()"
        @keydown.right.prevent="setQuery({ tab: tabs[(index + tabs.length - 1) % tabs.length][0] }); $event.currentTarget.parentElement.children[(index + tabs.length - 1) % tabs.length]?.focus()">{{ label }}</button>
    </nav>

    <p v-if="announcement" class="project-feedback" role="status">{{ announcement }}</p>
    <FolderError v-if="mutationError" :issue="mutationError" @retry="retryMutation" />
    <section v-show="active === 'files'" id="project-panel-files" role="tabpanel" aria-labelledby="project-tab-files" class="folder-files">
      <MediaUpload v-if="canEdit && project.data" :key="folderId" ref="uploader" dock :project-id="projectId" :occurrence-id="folderId"
        :context-label="header.data.title" :required-sensitive="project.data.is_sensitive" @links-updated="reloadAfterLinks" />
      <div class="folder-filters">
        <div class="folder-filter-types" aria-label="نوع الوسائط">
          <button v-for="[key, label] in typeOptions" :key="key" type="button" :aria-pressed="filters.media_type === key" @click="changeFilter('media_type', key)">{{ label }}</button>
        </div>
        <label class="folder-search"><AppIcon name="search" /><input v-model="search" type="search" aria-label="بحث داخل المجلد" placeholder="بحث داخل المجلد" maxlength="200" @input="searchLater" @keydown.enter.prevent="changeFilter('q', search.trim())" /></label>
        <label>الترتيب <select aria-label="الترتيب" :value="filters.ordering" @change="changeFilter('ordering', $event.target.value)">
          <option value="newest">الأحدث</option><option value="oldest">الأقدم</option><option value="filename">اسم الملف</option><option v-if="filters.ordering === 'relevance'" value="relevance">الأكثر صلة</option>
        </select></label>
        <div class="folder-filter-types folder-view-mode" aria-label="طريقة العرض">
          <button type="button" aria-label="شبكة" :aria-pressed="displayedView === 'grid'" @click="displayedView = 'grid'"><AppIcon name="grid_view" /></button>
          <button type="button" aria-label="قائمة" :aria-pressed="displayedView === 'list'" @click="displayedView = 'list'"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5h14M8 12h14M8 19h14M2 5h1M2 12h1M2 19h1" /></svg></button>
        </div>
      </div>

      <div v-if="canEdit && selected.size" class="folder-selection" role="region" aria-label="إجراءات الملفات المحددة">
        <strong>تم تحديد {{ selected.size.toLocaleString('ar-EG') }} ملف</strong>
        <button type="button" class="mams-button" @click="useAsSources">استخدام كمصادر لنسخة جديدة</button>
        <button type="button" class="mams-button folder-danger" @click="requestUnlink()">إلغاء الربط عن المجلد</button>
        <button type="button" class="mams-button" @click="selected = new Map()">إلغاء التحديد</button>
      </div>
      <details v-if="actionResult.length" class="project-card folder-unlink-results" open>
        <summary>أُلغي ربط {{ actionResult.filter(item => !item.error).length }} · تعذّر إلغاء ربط {{ actionResult.filter(item => item.error).length }}</summary>
        <ul><li v-for="item in actionResult" :key="item.asset.id"><span dir="auto">{{ item.asset.original_filename }}</span> · {{ item.error?.message || 'أُلغي الربط' }}</li></ul>
      </details>

      <div ref="resultsHeading" tabindex="-1" class="folder-results" aria-label="نتائج المجلد">
        <FolderError v-if="files.error" :issue="files.error" @retry="loadFiles()" />
        <div v-else-if="files.loading" class="folder-grid" role="status" aria-label="جارٍ تحميل ملفات المجلد">
          <span v-for="i in 8" :key="i" class="folder-skeleton folder-card-skeleton" />
        </div>
        <div v-else-if="files.data && !assets.length" class="project-card folder-empty" role="status">
          <AppIcon v-if="filters.q || filters.media_type" name="search" />
          <svg v-else class="mams-icon" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" /></svg>
          <h2>{{ filters.q || filters.media_type ? 'مفيش ملفات مطابقة' : 'المجلد فاضي' }}</h2>
          <p class="project-muted">{{ filters.q || filters.media_type ? 'جرّب بحثًا مختلفًا أو امسح الفلاتر.' : 'هتظهر الملفات هنا بعد ربطها بالمجلد.' }}</p>
          <button v-if="filters.q || filters.media_type" type="button" class="mams-button" @click="setQuery({ q: '', media_type: '', page: '' })">مسح الفلاتر</button>
          <button v-else-if="canEdit && uploader && (!project.data.is_sensitive || auth.isAdministrator)" type="button" class="mams-button mams-button-primary" @click="uploader.chooseFiles()">اختيار ملفات</button>
        </div>
        <template v-else-if="assets.length">
          <p v-if="filesPoll.waiting.value && !filesPoll.exhausted.value" class="project-muted" role="status">تعذّر تحديث المعاينات. سنحاول تلقائيًا.</p>
          <button v-if="filesPoll.exhausted.value && assets.some(pendingMedia)" type="button" class="mams-button" @click="filesPoll.restart(); loadFiles()">تحديث حالة المعاينات</button>
          <ul :class="['folder-grid', { 'folder-list': displayedView === 'list' }]">
            <li v-for="(asset, index) in assets" :key="asset.id" :class="['folder-asset', { 'is-selected': selected.has(asset.id) }]" :style="{ '--entry-delay': `${index * 40}ms` }">
              <button class="folder-card-open" type="button" :aria-label="`معاينة ${asset.original_filename}`" @click="openPreview(asset, index)">
                <div class="folder-thumb">
                  <template v-if="asset.thumbnail_url && !thumbFailed[asset.id]">
                    <img class="folder-thumb-fill" :src="asset.thumbnail_url" alt="" loading="lazy" />
                    <img class="folder-thumb-picture" :src="asset.thumbnail_url" alt="" loading="lazy" @error="thumbFailed[asset.id] = true" />
                  </template>
                  <div v-else class="folder-thumb-fallback" :class="{ 'is-error': failedMedia(asset) }">
                    <span v-if="pendingMedia(asset)" class="folder-spinner" aria-hidden="true" />
                    <AppIcon v-else :name="mediaIcons[asset.media_type] || 'description'" />
                    <span v-if="pendingMedia(asset)">جاري تجهيز المعاينة</span><span v-else-if="failedMedia(asset)">تعذرت المعالجة</span>
                  </div>
                  <span v-if="asset.is_sensitive" class="folder-lock"><AppIcon name="lock" />حساس</span>
                  <span v-if="asset.media_type === 'video' && asset.duration_seconds != null" class="folder-duration" dir="ltr">{{ mediaDuration(asset.duration_seconds) }}</span>
                </div>
                <div class="folder-card-caption">
                  <strong dir="auto" :title="asset.original_filename">{{ asset.original_filename }}</strong>
                  <span>{{ mediaTypes[asset.media_type] || 'ملف' }} · {{ mediaSize(asset.size_bytes) }}</span>
                </div>
              </button>
              <input v-if="canEdit" class="folder-card-check" type="checkbox" :aria-label="`تحديد ${asset.original_filename}`" :checked="selected.has(asset.id)" @change="chooseAsset(asset)" />
              <button v-if="canEdit && failedMedia(asset)" type="button" class="folder-media-retry mams-button" :disabled="!!retrying" @click="retryMedia(asset)">إعادة معالجة الملف</button>
            </li>
          </ul>
        </template>
        <nav v-if="files.data && files.data.count && !files.error && !files.loading" class="folder-pagination" aria-label="صفحات الملفات">
          <span>عرض {{ ((filters.page - 1) * filters.page_size + 1).toLocaleString('ar-EG') }}–{{ Math.min(filters.page * filters.page_size, files.data.count).toLocaleString('ar-EG') }} من {{ files.data.count.toLocaleString('ar-EG') }}</span>
          <label>ملفًا في الصفحة <select aria-label="عدد الملفات في الصفحة" :value="filters.page_size" @change="changeFilter('page_size', $event.target.value)"><option value="24">24</option><option value="48">48</option></select></label>
          <button type="button" class="mams-button" :disabled="!files.data.previous" @click="setQuery({ page: filters.page - 1 })">السابق</button>
          <span>{{ filters.page }} / {{ filePageCount }}</span>
          <button type="button" class="mams-button" :disabled="!files.data.next" @click="setQuery({ page: filters.page + 1 })">التالي</button>
        </nav>
      </div>
    </section>

    <template v-if="active !== 'files'">
      <FolderError v-if="panel?.error" :issue="panel.error" @retry="loadTab(active)" />
      <FolderError v-if="['versions', 'delivery'].includes(active) && workflowSummary.error" :issue="workflowSummary.error" @retry="loadWorkflowSummary" />
      <FolderError v-if="workflow.actionError" :issue="workflow.actionError" @retry="workflow.actionError = null; loadTab(active)" />
      <div v-if="!panel?.data && panel?.loading" class="folder-skeleton folder-heading-skeleton" role="status" aria-label="جارٍ تحميل التبويب" />
      <template v-if="panel?.data">
        <RouterLink v-if="active === 'versions' && (header.data?.final_asset || workflowSummary.data?.latest_approved_version?.output_asset)"
          :to="`/assets/${header.data?.final_asset || workflowSummary.data?.latest_approved_version?.output_asset}`" class="mams-button">عرض المخرج النهائي</RouterLink>
        <ProjectWorkflowPanels :key="folderId" :active="active" :project-id="projectId" :occurrence-id="folderId"
          :workflow="workflow" :can-edit="canEdit && !!project.data" :required-sensitive="project.data?.is_sensitive"
          :show-references="false"
          :initial-sources="initialSources" @sources-consumed="initialSources = []" @page="changeTabPage" />
      </template>
    </template>
  </section>
  <Teleport to="body">
    <Transition name="folder-lightbox" @after-leave="restoreViewerFocus">
      <FolderAssetViewer v-if="viewer" :asset="viewer.asset" :index="viewer.index" :count="viewer.count"
        :neighbors="viewerNeighbors" :busy="viewerBusy" :can-edit="canEdit" :issue="viewerIssue"
        @close="closePreview" @move="movePreview" @unlink="requestUnlink" />
    </Transition>
    <FolderConfirm v-if="confirm" :busy="actionBusy" :title="confirm.kind === 'delete' ? 'نقل المجلد إلى السلة' : 'إلغاء الربط عن المجلد'"
      :message="confirm.kind === 'delete' ? 'يمكن لمدير النظام استعادة المجلد من السلة. تظل ملفاته في المكتبة.' : 'ستُزال الروابط من هذا المجلد فقط. الملفات نفسها تظل محفوظة في المكتبة.'"
      @cancel="confirm = null" @confirm="confirmAction" />
  </Teleport>
</template>
