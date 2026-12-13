<script setup>
import { onMounted, reactive, ref } from 'vue'
import AppIcon from '../AppIcon.vue'
import { api } from '../../services/api'
import { adminBytes, adminDate, adminDestination, adminGroups, adminSections } from '../../services/admin'

import { useHealthStore } from '../../stores/health'

const health = useHealthStore()
const data = reactive({})
const busy = ref(true)
const failed = ref(false)
async function load() {
  busy.value = true
  failed.value = false
  await Promise.all([health.refresh(), ...Object.entries({
    users: 'users/', categories: 'categories/', tags: 'tags/', storage: 'security/storage/',
    backups: 'security/backups/', recycle: 'security/recycle/',
  }).map(async ([key, url]) => {
    try {
      data[key] = (await api.get(url)).data
    } catch {
      delete data[key]
      failed.value = true
    }
  })])
  busy.value = false
}
onMounted(load)
</script>
<template>
  <header class="admin-heading"><div><h1>نظرة عامة على الإدارة <span class="admin-badge">لمدير النظام فقط</span></h1><p>إدارة المستخدمين والصلاحيات والتصنيفات ومتابعة عمليات النظام.</p></div></header>
  <p v-if="busy" role="status" class="admin-muted">جارٍ تحميل ملخص الإدارة…</p>
  <p v-else-if="failed" role="alert" class="admin-message">تعذر تحميل بعض الملخصات. <button class="mams-button" @click="load">إعادة المحاولة</button></p>
  <section v-for="[title, keys] in adminGroups" :key="title" class="admin-group">
    <h2>{{ title }}</h2>
    <div class="admin-overview-grid" :class="{ 'is-operations': keys.length > 2 }">
      <RouterLink v-for="key in keys" :key="key" :to="adminDestination(key)" class="admin-card admin-overview-card">
        <span class="admin-overview-top"><span class="admin-tile-icon"><AppIcon :name="adminSections[key].icon" /></span><span><strong>{{ adminSections[key].label }}</strong><small>{{ adminSections[key].description }}</small></span><span class="admin-arrow" aria-hidden="true">←</span></span>
        <span class="admin-overview-meta">
          <template v-if="key === 'users' && data.users">{{ data.users.count }} مستخدم · 3 أدوار</template>
          <template v-else-if="key === 'categories' && data.categories">{{ data.categories.count }} تصنيف</template>
          <template v-else-if="key === 'tags' && data.tags">{{ data.tags.count }} وسم</template>
          <template v-else-if="key === 'recycle' && data.recycle">{{ data.recycle.count }} عنصر محذوف</template>
          <template v-else-if="key === 'storage' && data.storage">{{ adminBytes(data.storage.used_bytes) }} مستخدم من {{ adminBytes(data.storage.total_bytes) }} <progress :value="data.storage.used_percent" max="100" aria-label="نسبة استخدام التخزين" /></template>
          <template v-else-if="key === 'backups' && data.backups">{{ data.backups.results.find(row => row.state === 'complete') ? `آخر نسخة مكتملة في السجل الأخير: ${adminDate(data.backups.results.find(row => row.state === 'complete').completed_at)}` : 'لا توجد نسخة مكتملة في السجل الأخير' }}</template>
          <template v-else-if="key === 'health' && health.checks">واجهة البرمجة: {{ health.live === 'ok' ? 'متاحة' : 'غير مؤكدة' }} · قاعدة البيانات وRedis: {{ health.checks.database === 'ok' && health.checks.redis === 'ok' ? 'جاهزان' : 'اتصال جزئي' }}</template>
          <template v-else-if="key === 'audit'">للقراءة فقط</template>
          <template v-else-if="key === 'permissions'">عرض · معاينة · تنزيل · تعديل</template>
          <template v-else>عرض التفاصيل</template>
        </span>
      </RouterLink>
    </div>
  </section>
</template>
