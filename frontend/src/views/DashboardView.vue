<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import { useDashboardStore } from '../stores/dashboard'
import { productionLabels } from '../services/workflow'
import '../dashboard-redesign.css'
import DashboardHero from '../components/DashboardHero.vue'
import AppIcon from '../components/AppIcon.vue'
import DashboardEditor from '../components/DashboardEditor.vue'
import { api } from '../services/api'
import { dashboardDefaults } from '../services/dashboard'
const auth = useAuthStore(), dashboard = useDashboardStore()
const name = computed(() => auth.user?.username || '')
const canEdit = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
const layout = ref(null), layoutError = ref(false), layoutLoading = ref(false), editing = ref(false), savedNotice = ref('')
let layoutSequence = 0
const settings = computed(() => layout.value?.settings || dashboardDefaults)
const failedImages = ref({})
const activeProjects = computed(() => settings.value.project_mode === 'selected'
  ? settings.value.projects.map(card => {
    const project = layout.value?.projects.find(project => project.id === card.project)
    return project ? { ...project, image_asset: card.image_asset, dashboard_note: card.note } : null
  }).filter(Boolean)
  : dashboard.projects.rows.filter(project => project.status === 'active').slice(0, 3))
const overdue = computed(() => dashboard.notifications.rows.find(item => item.kind === 'overdue' && !item.read_at))
const shortcutRoutes = [
  { to: '/library', title: 'مكتبة الوسائط', subtitle: 'تصفّح المواد المتاحة', icon: 'video_library' },
  { to: '/upload', title: 'رفع ملفات', subtitle: 'أضف مواد إلى المكتبة', icon: 'cloud_upload' },
  { to: '/calendar', title: 'تقويم العمل', subtitle: 'المجلدات ومواعيد المشروعات', icon: 'calendar_today' },
  { to: '/deliveries', title: 'التسليمات', subtitle: 'متابعة تسليم الإصدارات', icon: 'local_shipping' },
]
const shortcuts = computed(() => shortcutRoutes
  .filter(link => link.to !== '/upload' || canEdit.value)
  .map(link => ({ ...link, ...settings.value.shortcuts.find(card => card.to === link.to) })))
const projectTypes = {
  recurring_occasion: ['مشروع متكرر', 'calendar_today'],
  ongoing: ['مشروع مستمر', 'movie_creation'],
  one_time: ['مشروع لمرة واحدة', 'folder_open'],
}
const relativeFormatter = new Intl.RelativeTimeFormat('ar-EG', { numeric: 'auto' })
function relativeDate(value) {
  if (!value) return ''
  const minutes = (new Date(value).getTime() - Date.now()) / 60000
  if (!Number.isFinite(minutes)) return ''
  if (Math.abs(minutes) < 60) return relativeFormatter.format(Math.trunc(minutes), 'minute')
  if (Math.abs(minutes) < 1440) return relativeFormatter.format(Math.trunc(minutes / 60), 'hour')
  return relativeFormatter.format(Math.trunc(minutes / 1440), 'day')
}
function artwork(asset) {
  const url = asset.thumbnail_url || (asset.media_type === 'image' ? asset.preview_url : null)
  return url && !failedImages.value[url] ? url : null
}
function shortcutImage(id) {
  const url = layout.value?.images.find(image => image.id === id)?.url
  return url && !failedImages.value[url] ? url : null
}
async function loadLayout() {
  const current = ++layoutSequence, actor = auth.user
  layoutLoading.value = true
  layoutError.value = false
  try {
    const { data } = await api.get('dashboard-layout/')
    if (!data.settings || !Array.isArray(data.projects) || !Array.isArray(data.images)) throw new Error('Invalid layout')
    if (current === layoutSequence && auth.user === actor) layout.value = data
  } catch { if (current === layoutSequence && auth.user === actor) layoutError.value = true }
  finally { if (current === layoutSequence) layoutLoading.value = false }
}
function saved(data) { layout.value = data; editing.value = false; savedNotice.value = 'تم حفظ تخصيص الداشبورد.' }
function closeEditor() { editing.value = false; loadLayout() }
watch(() => auth.user, () => { layoutSequence++; layout.value = null; editing.value = false; loadLayout() })
const typeIcons = { image: 'photo_camera', video: 'play_arrow', audio: 'graphic_eq', project_file: 'description' }
function duration(value) {
  if (value == null) return ''
  const seconds = Math.floor(Number(value))
  return `${Math.floor(seconds / 60).toString().padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`
}
onMounted(() => { dashboard.loadContent(); loadLayout() })
onBeforeUnmount(() => {
  layoutSequence++
  for (const name of ['media', 'projects']) dashboard.requests[name] = (dashboard.requests[name] || 0) + 1
})
</script>

<template>
  <div class="mams-dashboard">
    <DashboardHero
      :assets="settings.show_recent && !dashboard.media.error ? dashboard.media.rows : []" :greeting="settings.welcome_text"
      :name="name" :hide-media-state="!settings.show_recent" :loading="dashboard.media.loading" :error="dashboard.media.error" :can-edit="canEdit"
      :can-customize="auth.isAdministrator" :editor-disabled="!layout || layoutLoading || editing"
      @customize="editing = true; savedNotice = ''"
    />
    <p v-if="savedNotice" role="status">{{ savedNotice }}</p>
    <p v-if="layoutError" role="status">تعذر تحميل تخصيص الداشبورد. <button class="mams-link" @click="loadLayout">إعادة تحميل التخصيص</button></p>
    <DashboardEditor v-if="editing && auth.isAdministrator && layout" :layout="layout" @saved="saved" @cancel="closeEditor" />
    <div v-if="overdue" class="mams-overdue"><span class="mams-dot" /><p><strong>تنبيه موعد متأخر:</strong> <span dir="auto">{{ overdue.occurrence_title || overdue.project_name }}</span></p><RouterLink :to="{ path: `/projects/${overdue.project}/workflow`, query: overdue.occurrence ? { occurrence: overdue.occurrence } : {} }">عرض<AppIcon name="arrow_back" /></RouterLink></div>
    <section v-if="settings.show_recent" aria-labelledby="recent-media-heading" :aria-busy="dashboard.media.loading">
      <div class="mams-section-heading dash-rise dash-section-heading"><h2 id="recent-media-heading">{{ settings.recent_title }}</h2><RouterLink to="/library">عرض المكتبة<AppIcon name="arrow_back" /></RouterLink></div>
      <div v-if="dashboard.media.loading" class="mams-media-loading" role="status"><div class="mams-skeleton" /><div class="mams-skeleton" /><div class="mams-skeleton" /><span>جارٍ تحميل المواد…</span></div>
      <div v-else-if="dashboard.media.error" class="mams-empty mams-media-empty" role="alert"><AppIcon name="error" /><h3>تعذر عرض المواد</h3><p>{{ dashboard.media.error }}</p><button class="mams-button" @click="dashboard.loadPart('media', 'assets/', { page_size: 7, ordering: 'newest' })"><AppIcon name="refresh" />إعادة المحاولة</button></div>
      <div v-else-if="!dashboard.media.rows.length" class="mams-empty mams-media-empty"><span class="mams-empty-icon"><AppIcon name="video_library" /></span><h3>مكتبتك جاهزة لاستقبال المواد</h3><p>لا توجد أصول إعلامية متاحة لعرضها حاليًا.</p><RouterLink v-if="canEdit" class="mams-button mams-button-primary" to="/upload"><AppIcon name="cloud_upload" />رفع أول ملف</RouterLink><RouterLink v-else class="mams-button" to="/library">فتح المكتبة<AppIcon name="arrow_back" /></RouterLink></div>
      <div v-else class="mams-media-grid dash-rise dash-grid">
        <RouterLink v-for="(asset, index) in dashboard.media.rows.slice(0, 5)" :key="asset.id" :to="`/assets/${asset.id}`" class="mams-media-tile" :class="{ 'mams-media-featured': index === 0 }" :aria-label="asset.original_filename">
          <img v-if="artwork(asset)" :src="artwork(asset)" alt="" loading="lazy" @error="failedImages[$event.target.getAttribute('src')] = true" />
          <AppIcon v-else class="mams-media-fallback" :name="typeIcons[asset.media_type] || 'description'" />
          <div class="mams-media-scrim" />
          <span v-if="asset.is_sensitive" class="mams-restricted"><AppIcon name="lock" />مقيّد</span>
          <span v-if="asset.duration_seconds != null" class="mams-timecode" dir="ltr">{{ duration(asset.duration_seconds) }}</span><span v-else class="mams-timecode"><AppIcon :name="typeIcons[asset.media_type] || 'description'" /></span>
          <span v-if="asset.media_type === 'video'" class="mams-play"><AppIcon name="play_arrow" /></span>
          <div class="mams-media-caption"><h3 dir="auto" :title="asset.original_filename">{{ asset.original_filename }}</h3><p v-if="asset.uploader?.username" dir="auto">{{ asset.uploader.username }}</p></div>
        </RouterLink>
      </div>
    </section>
    <div v-if="settings.show_shortcuts || settings.show_projects" class="mams-lower-grid dash-rise dash-lower" :class="{ 'has-single-widget': !settings.show_shortcuts || !settings.show_projects }">
      <section v-if="settings.show_shortcuts" class="mams-card mams-shortcuts" aria-labelledby="quick-heading"><div class="mams-card-heading"><h2 id="quick-heading">{{ settings.quick_title }} <small>{{ settings.quick_subtitle }}</small></h2><AppIcon name="folder_open" /></div><div class="mams-shortcut-list"><RouterLink v-for="(link,index) in shortcuts" :key="index" :to="link.to" class="mams-shortcut"><span class="mams-shortcut-icon"><img v-if="shortcutImage(link.image_asset)" :src="shortcutImage(link.image_asset)" alt="" @error="failedImages[$event.target.getAttribute('src')] = true" /><AppIcon v-else :name="link.icon" /></span><span class="mams-shortcut-copy"><strong>{{ link.title }}</strong><small>{{ link.subtitle }}</small></span><span class="mams-shortcut-open">فتح<AppIcon name="arrow_back" /></span></RouterLink></div></section>
      <section v-if="settings.show_projects" class="mams-card mams-projects" aria-labelledby="projects-heading" :aria-busy="settings.project_mode === 'automatic' && dashboard.projects.loading"><div class="mams-card-heading"><h2 id="projects-heading">{{ settings.projects_title }}</h2><RouterLink to="/workflows">عرض الكل<AppIcon name="arrow_back" /></RouterLink></div>
        <p v-if="settings.project_mode === 'automatic' && dashboard.projects.loading" class="mams-section-state" role="status">جارٍ تحميل المشروعات…</p>
        <div v-else-if="settings.project_mode === 'automatic' && dashboard.projects.error" class="mams-section-state" role="alert"><p>{{ dashboard.projects.error }}</p><button class="mams-link" @click="dashboard.loadPart('projects', 'projects/')">إعادة المحاولة</button></div>
        <div v-else-if="!activeProjects.length" class="mams-empty mams-project-empty"><AppIcon name="movie_creation" /><h3>{{ settings.project_mode === 'selected' ? 'لا توجد مشروعات مختارة متاحة لحسابك' : 'لا توجد مشروعات نشطة في النتائج الأخيرة' }}</h3><p>ابدأ من صفحة المشروعات أو تصفّح السجل المتاح.</p><RouterLink class="mams-link" to="/workflows">فتح المشروعات<AppIcon name="arrow_back" /></RouterLink></div>
        <div v-else class="mams-project-list">
          <RouterLink v-for="project in activeProjects" :key="project.id" :to="`/projects/${project.id}/workflow`" class="mams-project-row">
            <span class="mams-project-art"><AppIcon :name="projectTypes[project.project_type]?.[1] || 'movie_creation'" /></span>
            <span class="mams-project-copy">
              <strong dir="auto">{{ project.name }}</strong>
              <span v-if="project.project_type" class="mams-project-status">{{ projectTypes[project.project_type]?.[0] }}</span>
              <span v-if="project.dashboard_note" class="mams-project-note" aria-label="تعليق الداشبورد">{{ project.dashboard_note }}</span>
              <span v-else-if="project.production_status" class="mams-project-status">{{ productionLabels[project.production_status] || project.production_status }}</span>
            </span>
            <time v-if="relativeDate(project.updated_at)" class="mams-project-date" :datetime="project.updated_at">{{ relativeDate(project.updated_at) }}</time>
          </RouterLink>
        </div>
      </section>
    </div>
  </div>
</template>
