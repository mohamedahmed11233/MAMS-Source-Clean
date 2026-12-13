import { createRouter, createWebHistory } from 'vue-router'
import FoundationView from '../views/FoundationView.vue'
import NotFoundView from '../views/NotFoundView.vue'
import LoginView from '../views/LoginView.vue'
import ProfileView from '../views/ProfileView.vue'
import UploadView from '../views/UploadView.vue'
import LibraryView from '../views/LibraryView.vue'
import MediaLibraryView from '../views/MediaLibraryView.vue'
import AssetDetailView from '../views/AssetDetailView.vue'
import WorkflowsView from '../views/WorkflowsView.vue'
import ProjectWorkflowView from '../views/ProjectWorkflowView.vue'
import CalendarView from '../views/CalendarView.vue'
import NotificationsView from '../views/NotificationsView.vue'
import SecurityView from '../views/SecurityView.vue'
import DashboardView from '../views/DashboardView.vue'
import DeliveriesView from '../views/DeliveriesView.vue'
import DeliveryDetailView from '../views/DeliveryDetailView.vue'
import { useAuthStore } from '../stores/auth'

export const routes = [
  { path: '/welcome', redirect: { name: 'dashboard' } },
  { path: '/dashboard', name: 'dashboard', component: DashboardView, meta: { requiresAuth: true } },
  { path:'/security', name:'security', component:SecurityView, meta:{ requiresAuth:true, administrator:true } },
  { path: '/calendar', name: 'calendar', component: CalendarView, meta: { requiresAuth: true } },
  { path: '/deliveries', name: 'deliveries', component: DeliveriesView, meta: { requiresAuth: true } },
  { path: '/deliveries/:id(\\d+)', name: 'delivery-detail', component: DeliveryDetailView, meta: { requiresAuth: true } },
  { path: '/notifications', name: 'notifications', component: NotificationsView, meta: { requiresAuth: true } },
  { path: '/', redirect: { name: 'dashboard' } },
  { path: '/system-status', name: 'foundation', component: FoundationView },
  { path: '/login', name: 'login', component: LoginView },
  { path: '/profile', name: 'profile', component: ProfileView, meta: { requiresAuth: true } },
  { path: '/users', name: 'users', component: SecurityView, meta: { requiresAuth: true, administrator: true } },
  { path: '/upload', name: 'upload', component: UploadView, meta: { requiresAuth: true, editor: true } },
  { path: '/library', alias: '/search', name: 'library', component: MediaLibraryView, meta: { requiresAuth: true } },
  { path: '/workflows', name: 'workflows', component: WorkflowsView, meta: { requiresAuth: true } },
  { path: '/projects/:id(\\d+)/workflow', name: 'project-workflow', component: ProjectWorkflowView, meta: { requiresAuth: true } },
  { path: '/projects/:projectId(\\d+)/folders/:occurrenceId(\\d+)', name: 'folder-detail', component: () => import('../views/FolderDetailView.vue'), meta: { requiresAuth: true } },
  { path: '/assets/:id(\\d+)', name: 'asset-detail', component: AssetDetailView, meta: { requiresAuth: true } },
  { path: '/projects/:projectId(\\d+)/assets', name: 'project-assets', component: LibraryView, meta: { requiresAuth: true } },
  { path: '/:pathMatch(.*)*', name: 'not-found', component: NotFoundView },
]
export function safeRedirect(value) {
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//') &&
    !value.includes('\\') && !value.startsWith('/login') ? value : '/profile'
}

export async function authGuard(to) {
  const auth = useAuthStore()
  if (!to.meta.requiresAuth) return true
  await auth.restore()
  if (!auth.user) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.meta.administrator && !auth.isAdministrator) return { name: 'profile' }
  if (to.name === 'security' && to.query?.tab === 'health') return { name: 'foundation', replace: true }
  if (to.meta.editor && !['editor', 'administrator'].includes(auth.user.role)) return { name: 'profile' }
  return true
}

const router = createRouter({ history: createWebHistory(), routes })
router.beforeEach(authGuard)
export default router
