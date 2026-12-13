<script setup>
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from './stores/auth'
import AppLayout from './components/AppLayout.vue'
const auth = useAuthStore()
const route = useRoute()
onMounted(() => auth.restore())
</script>

<template>
  <RouterView v-if="route.name === 'login'" />
  <AppLayout v-else-if="(route.meta.requiresAuth || route.name === 'foundation') && auth.user" :pilot="['dashboard', 'upload', 'library', 'asset-detail', 'project-workflow', 'folder-detail', 'workflows', 'calendar', 'deliveries', 'delivery-detail', 'security', 'users', 'profile', 'foundation'].includes(route.name)"><RouterView /></AppLayout>
  <div v-else-if="route.name" class="mams-layout" dir="rtl" lang="ar">
    <a href="#main" class="mams-skip">انتقل إلى المحتوى</a>
    <header class="mams-public-header">
      <RouterLink to="/" aria-label="MAMS الصفحة الرئيسية"><strong dir="ltr">MAMS</strong></RouterLink>
      <RouterLink :to="auth.user ? '/dashboard' : '/login'">{{ auth.user ? 'لوحة التحكم' : 'تسجيل الدخول' }}</RouterLink>
    </header>
    <main id="main" class="mams-public-status"><RouterView /></main>
  </div>
</template>
