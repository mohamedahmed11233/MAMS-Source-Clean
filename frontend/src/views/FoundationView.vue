<script setup>
import { onMounted } from 'vue'
import { useHealthStore } from '../stores/health'
import ServiceStatus from '../components/ServiceStatus.vue'
import '../account-status.css'
const health = useHealthStore()
onMounted(() => health.refresh())
</script>

<template>
  <section class="account-status-page" aria-labelledby="status-title" :aria-busy="health.loading">
    <header class="account-status-heading"><div><h1 id="status-title">حالة النظام</h1><p>متابعة الاتصال بخدمات النظام الأساسية.</p></div><button class="mams-button" :disabled="health.loading" @click="health.refresh()">{{ health.loading ? 'جارٍ الفحص…' : 'إعادة الفحص' }}</button></header>
    <p v-if="health.error" role="alert" class="account-status-notice is-error">{{ health.error }}</p>
    <p v-if="health.loading" role="status" class="account-status-notice">جارٍ التحقق من الاتصال بالخدمات…</p>
    <div class="account-status-columns system-status-services" aria-live="polite">
      <article class="account-status-card system-service"><header><h2>واجهة البرمجة</h2></header><ServiceStatus name="API" :status="health.live" /></article>
      <article class="account-status-card system-service"><header><h2>قاعدة البيانات</h2></header><ServiceStatus name="PostgreSQL" :status="health.checks?.database" /></article>
      <article class="account-status-card system-service"><header><h2>ذاكرة التخزين المؤقت</h2></header><ServiceStatus name="Redis" :status="health.checks?.redis" /></article>
    </div>
    <p v-if="health.checkedAt" class="account-status-checked">آخر فحص <time :datetime="health.checkedAt">{{ new Date(health.checkedAt).toLocaleString('ar-EG', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Cairo' }) }}</time> · توقيت طابا</p>
    <p class="account-status-notice">تُحدّث نتائج اتصال الخدمات عند فتح الصفحة أو اختيار إعادة الفحص.</p>
  </section>
</template>
