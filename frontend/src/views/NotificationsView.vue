<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../services/api'
import { workflowError, dateLabel } from '../services/workflow'
const items = ref([]), loading = ref(false), error = ref(''), page = ref(1), next = ref(false)
async function load(number = 1) {
  loading.value = true; error.value = ''; page.value = number
  try { const { data } = await api.get('notifications/', { params: { page: number } }); items.value = data.results; next.value = Boolean(data.next) }
  catch (failure) { items.value = []; error.value = workflowError(failure) }
  finally { loading.value = false }
}
async function read(item) { try { const { data } = await api.post(`notifications/${item.id}/read/`, {}); Object.assign(item, data) } catch (failure) { error.value = workflowError(failure) } }
onMounted(load)
</script>
<template><section class="space-y-6"><h1 class="text-3xl font-bold">الإشعارات والتذكيرات</h1><p class="text-slate-400">تظهر التذكيرات للمسؤولين عن المشروع والمكلّفين به. تتطلب الإشعارات التلقائية تشغيل عامل المهام والجدولة.</p><button class="secondary" @click="load(page)">تحديث</button><p v-if="loading" role="status">جارٍ التحميل…</p><p v-if="error" class="notice" role="alert">{{ error }}</p><p v-if="!loading && !error && !items.length" class="panel">لا توجد إشعارات متاحة.</p><ul class="space-y-4"><li v-for="item in items" :key="item.id" class="panel"><strong>{{ item.kind === 'overdue' ? 'تجاوز الموعد النهائي' : 'تذكير بموعد قريب' }}</strong><p class="mt-2" dir="auto">{{ item.project_name }} {{ item.occurrence_title || '' }}</p><p class="my-3 text-sm text-slate-400">{{ dateLabel(item.created_at) }}</p><RouterLink class="text-cyan-300 me-4" :to="{ path: `/projects/${item.project}/workflow`, query: item.occurrence ? { occurrence: item.occurrence } : {} }">فتح سير العمل</RouterLink><button v-if="!item.read_at" class="secondary" @click="read(item)">تعليم كمقروء</button><span v-else class="text-slate-400">مقروء</span></li></ul><nav class="flex gap-3"><button class="secondary" :disabled="page <= 1" @click="load(page-1)">السابق</button><button class="secondary" :disabled="!next" @click="load(page+1)">التالي</button></nav></section></template>
