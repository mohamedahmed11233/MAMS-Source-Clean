<script setup>
import { computed, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import AdminOverview from '../components/admin/AdminOverview.vue'
import AdminOperations from '../components/admin/AdminOperations.vue'
import AdminPermissions from '../components/admin/AdminPermissions.vue'
import AdminTaxonomy from '../components/admin/AdminTaxonomy.vue'
import UsersView from './UsersView.vue'
import AppIcon from '../components/AppIcon.vue'
import { adminDestination, adminGroups, adminSections } from '../services/admin'
import '../admin.css'

const route = useRoute()
const AdminFolderImport = defineAsyncComponent(() => import('../components/admin/AdminFolderImport.vue'))
const section = computed(() => {
  if (route.name === 'users') return 'users'
  const tab = route.query.tab
  return typeof tab === 'string' && tab !== 'health' && Object.hasOwn(adminSections, tab) ? tab : 'overview'
})
</script>

<template>
  <section class="admin-console">
    <nav class="admin-nav admin-card" aria-label="أقسام الإدارة">
      <RouterLink :to="adminDestination('overview')" :aria-current-value="section === 'overview' ? 'page' : 'false'" :class="{ 'is-current': section === 'overview' }">
        <AppIcon name="grid_view" />نظرة عامة
      </RouterLink>
      <div v-for="[label, keys] in adminGroups" :key="label" class="admin-nav-group" role="group" :aria-label="label">
        <span class="admin-nav-label">{{ label }}</span>
        <RouterLink v-for="key in keys" :key="key" :to="adminDestination(key)" :aria-current-value="section === key ? 'page' : 'false'" :class="{ 'is-current': section === key }">
          <AppIcon :name="adminSections[key].icon" /><span>{{ adminSections[key].label }}</span>
        </RouterLink>
      </div>
    </nav>
    <div class="admin-content">
      <AdminOverview v-if="section === 'overview'" />
      <UsersView v-else-if="section === 'users'" />
      <AdminPermissions v-else-if="section === 'permissions'" />
      <AdminTaxonomy v-else-if="['categories', 'tags'].includes(section)" :key="section" :kind="section" />
      <AdminFolderImport v-else-if="section === 'folder-import'" />
      <AdminOperations v-else :key="section" :section="section" />
    </div>
  </section>
</template>
