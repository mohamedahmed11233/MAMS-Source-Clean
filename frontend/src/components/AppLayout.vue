<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useDashboardStore } from '../stores/dashboard'
import { roleLabels } from '../services/api'
import AppIcon from './AppIcon.vue'
import BrandLogo from './BrandLogo.vue'

defineProps({ pilot: Boolean })
const auth = useAuthStore(), dashboard = useDashboardStore(), route = useRoute(), router = useRouter()
const menuOpen = ref(false), isMobile = ref(false), menuButton = ref(null), sidebar = ref(null), query = ref('')
const profileMenu = ref(null)
const recycleActive = computed(() => route.name === 'security' && route.query.tab === 'recycle')
const adminActive = computed(() => route.name === 'users' || (route.name === 'security' && !recycleActive.value))
const searchResults = computed(() => route.name === 'library' && (route.path === '/search' || Boolean(route.query.q)))
const displayName = computed(() => [auth.user?.first_name, auth.user?.last_name].filter(Boolean).join(' ') || auth.user?.username || '')
const initials = computed(() => displayName.value.split(/\s+/).map(part => part[0]).slice(0, 2).join('.'))
const canEdit = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
const links = computed(() => [
  { to: '/dashboard', label: 'لوحة التحكم', icon: 'grid_view', active: route.name === 'dashboard' },
  { to: '/library', label: 'المكتبة', icon: 'video_library', active: ['library', 'asset-detail', 'project-assets'].includes(route.name) },
  { to: '/workflows', label: 'المشاريع', icon: 'movie_creation', active: ['workflows', 'project-workflow', 'folder-detail'].includes(route.name) },
  { to: '/calendar', label: 'التقويم', icon: 'calendar_today', active: route.name === 'calendar' },
  ...(canEdit.value ? [{ to: '/upload', label: 'رفع ملفات', icon: 'cloud_upload', active: route.name === 'upload' }] : []),
  { to: '/deliveries', label: 'التسليمات', icon: 'local_shipping', active: ['deliveries', 'delivery-detail'].includes(route.name) },
  ...(auth.isAdministrator ? [
    { to: { name: 'security', query: { tab: 'recycle' } }, label: 'سلة المحذوفات', icon: 'delete', active: recycleActive.value },
  ] : []),
])
const unread = computed(() => dashboard.notifications.rows.some(item => !item.read_at))
const successfulBackup = computed(() => dashboard.backups.rows.find(item => item.state === 'complete' && item.completed_at))
const backupLabel = computed(() => dashboard.backups.loading ? 'جارٍ التحقق من النسخ الاحتياطي…'
  : dashboard.backups.error ? 'تعذر التحقق من النسخ الاحتياطي'
    : successfulBackup.value ? `آخر نسخة مؤكدة: ${new Date(successfulBackup.value.completed_at).toLocaleString('ar-EG', { dateStyle: 'short', timeStyle: 'short' })}` : 'لا توجد نسخة مؤكدة في السجل الأخير')
const recentBackup = computed(() => successfulBackup.value && Date.now() - new Date(successfulBackup.value.completed_at).getTime() < 26 * 3600000)
let mediaQuery, previousOverflow
function search() {
  const value = query.value.trim()
  if (route.name === 'library') {
    const next = { ...route.query }; delete next.page
    if (value) next.q = value
    else { delete next.q; if (next.ordering === 'relevance') delete next.ordering }
    router.push({ path: route.path, query: next })
  } else if (value) { router.push({ path: '/library', query: { q: value } }); query.value = '' }
}
watch(() => [route.name, route.query.q], () => {
  query.value = route.name === 'library' && typeof route.query.q === 'string' ? route.query.q : ''
}, { immediate: true })
async function closeMenu() { menuOpen.value = false; await nextTick(); menuButton.value?.focus() }
async function toggleMenu() {
  if (menuOpen.value) return closeMenu()
  menuOpen.value = true; await nextTick(); sidebar.value?.querySelector('a')?.focus()
}
function trapFocus(event) {
  if (!isMobile.value || !menuOpen.value || event.key !== 'Tab') return
  const items = [...sidebar.value.querySelectorAll('a, button:not([disabled])')]
  if (event.shiftKey && document.activeElement === items[0]) { event.preventDefault(); items.at(-1)?.focus() }
  else if (!event.shiftKey && document.activeElement === items.at(-1)) { event.preventDefault(); items[0]?.focus() }
}
function closeProfile(restoreFocus = false) {
  if (!profileMenu.value?.open) return
  profileMenu.value.open = false
  if (restoreFocus) profileMenu.value.querySelector('summary')?.focus()
}
function closeProfileOutside(event) {
  if (!profileMenu.value?.contains(event.target)) closeProfile()
}
function viewportChanged() { isMobile.value = mediaQuery.matches; if (!isMobile.value) menuOpen.value = false }
watch(() => route.fullPath, () => { menuOpen.value = false; closeProfile() })
watch(menuOpen, open => {
  if (open) { previousOverflow = document.body.style.overflow; document.body.style.overflow = 'hidden' }
  else if (previousOverflow !== undefined) { document.body.style.overflow = previousOverflow; previousOverflow = undefined }
})
async function logout() { try { await auth.logout(); await router.push('/login') } catch { /* auth.error rendered in shell */ } }
onMounted(() => {
  dashboard.loadHeader()
  document.addEventListener('pointerdown', closeProfileOutside)
  if (window.matchMedia) { mediaQuery = window.matchMedia('(max-width: 1023px)'); viewportChanged(); mediaQuery.addEventListener('change', viewportChanged) }
})
onBeforeUnmount(() => {
  mediaQuery?.removeEventListener('change', viewportChanged)
  if (previousOverflow !== undefined) document.body.style.overflow = previousOverflow
  document.removeEventListener('pointerdown', closeProfileOutside)
  dashboard.clear()
})
</script>

<template>
  <div class="mams-layout" :class="{ 'is-cinematic-dashboard': route.name === 'dashboard' }" dir="rtl" lang="ar" @keydown.esc="menuOpen && closeMenu()">
    <a href="#main" class="mams-skip">انتقل إلى المحتوى</a>
    <button v-if="menuOpen && isMobile" class="mams-backdrop" aria-label="إغلاق قائمة التنقل" tabindex="-1" @click="closeMenu" />
    <aside id="app-sidebar" ref="sidebar" class="mams-sidebar" :class="{ 'is-open': menuOpen }" :inert="isMobile && !menuOpen" :role="isMobile && menuOpen ? 'dialog' : undefined" :aria-modal="isMobile && menuOpen ? true : undefined" aria-label="التنقل الرئيسي" @keydown="trapFocus">
      <RouterLink to="/dashboard" class="mams-brand"><BrandLogo /><span><strong>نظام إدارة الأصول الإعلامية</strong><small dir="ltr">MAMS</small></span></RouterLink>
      <button v-if="isMobile" class="mams-mobile-close" aria-label="إغلاق القائمة" @click="closeMenu"><AppIcon name="close" /></button>
      <nav class="mams-nav"><RouterLink v-for="link in links" :key="link.label" :to="link.to" :class="{ active: link.active }" :aria-current="link.active ? 'page' : undefined"><svg v-if="link.icon === 'local_shipping'" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M2 5h13v12H2z M15 9h4l3 4v4h-7" /><circle cx="6" cy="18" r="2" fill="#111827" /><circle cx="18" cy="18" r="2" fill="#111827" /></svg><AppIcon v-else :name="link.icon" /><span>{{ link.label }}</span></RouterLink></nav>
      <nav v-if="auth.isAdministrator" class="mams-nav mams-sidebar-bottom" aria-label="الإدارة">
        <RouterLink to="/security" :class="{ active: adminActive }" :aria-current="adminActive ? 'location' : undefined"><AppIcon name="settings" />الإدارة</RouterLink>
      </nav>
    </aside>
    <div class="mams-body" :inert="isMobile && menuOpen">
      <header class="mams-header" :class="{ 'mams-search-results-header': searchResults }">
        <button ref="menuButton" class="mams-menu-button mams-icon-button" :aria-expanded="menuOpen" aria-controls="app-sidebar" aria-label="فتح قائمة التنقل" @click="toggleMenu"><AppIcon name="menu" /></button>
        <form v-if="!searchResults" class="mams-search" role="search" @submit.prevent="search"><AppIcon name="search" /><input v-model="query" aria-label="بحث في الوسائط" placeholder="بحث في الوسائط…" maxlength="200" /><button type="submit" class="mams-sr-only">بحث</button></form>
        <div class="mams-header-tools">
          <RouterLink v-if="auth.isAdministrator" :to="{ name: 'security', query: { tab: 'backups' } }" class="mams-backup" :title="backupLabel"><span class="mams-dot" :class="{ healthy: recentBackup && !dashboard.backups.error }" /><span>{{ backupLabel }}</span></RouterLink>
          <RouterLink to="/notifications" class="mams-icon-button mams-notification" :aria-label="dashboard.notifications.error ? 'الإشعارات — تعذر تحديث الحالة' : unread ? 'الإشعارات — توجد إشعارات غير مقروءة' : 'الإشعارات'"><AppIcon name="notifications" /><span v-if="unread" class="mams-unread" /></RouterLink>
          <details ref="profileMenu" class="mams-profile-menu" @keydown.esc.stop="closeProfile(true)">
            <summary class="mams-profile" aria-label="قائمة الحساب">
              <span class="mams-avatar" aria-hidden="true">{{ initials }}</span>
              <span class="mams-user-name"><strong dir="auto">{{ displayName }}</strong><small>{{ roleLabels[auth.user?.role] }}</small></span>
              <AppIcon name="expand_more" />
            </summary>
            <nav class="mams-profile-links" aria-label="خيارات الحساب">
              <RouterLink to="/profile" @click="closeProfile()"><AppIcon name="person" />حسابي</RouterLink>
              <RouterLink :to="{ name: 'foundation' }" @click="closeProfile()"><AppIcon name="monitor_heart" />حالة النظام</RouterLink>
            </nav>
          </details>
          <button v-if="auth.user" type="button" class="mams-button mams-logout" :disabled="auth.busy" @click="logout">
            <AppIcon name="logout" />
            تسجيل الخروج
          </button>
        </div>
      </header>
      <main id="main" class="mams-main" tabindex="-1">
        <p v-if="auth.error" class="mams-error" role="alert">{{ auth.error }}</p>
        <div :class="pilot ? 'mams-pilot' : 'legacy-workspace bg-slate-950 text-slate-100'"><slot /></div>
      </main>
    </div>
  </div>
</template>
