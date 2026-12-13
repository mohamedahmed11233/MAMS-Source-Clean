<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { api } from '../services/api'
import { workflowError } from '../services/workflow'
const props = defineProps({ versions: { type: Array, default: () => [] } })
const left = ref(''), right = ref(''), result = ref(null), loading = ref(false), error = ref(''), position = ref(50)
let sequence = 0
async function compare() {
  if (!left.value || !right.value) return
  const current = ++sequence; loading.value = true; result.value = null; error.value = ''
  try {
    const { data } = await api.get(`versions/${left.value}/compare/`, { params: { other: right.value } })
    if (sequence === current) result.value = data
  } catch (failure) { if (sequence === current) error.value = workflowError(failure) }
  finally { if (sequence === current) loading.value = false }
}
onBeforeUnmount(() => sequence++)
</script>
<template>
  <section class="panel space-y-4"><h2 class="text-xl font-semibold">مقارنة الإصدارات</h2><p class="text-sm text-slate-400">اختر إصدارين من صفحة السجل الحالية. المقارنة البصرية متاحة عند وجود معاينات متوافقة.</p>
    <form class="flex flex-wrap items-end gap-3" @submit.prevent="compare"><label>قبل<select v-model="left" class="field mt-1"><option value="">اختر إصدارًا</option><option v-for="version in versions" :key="version.id" :value="version.id">إصدار {{ version.number }}</option></select></label><label>بعد<select v-model="right" class="field mt-1"><option value="">اختر إصدارًا</option><option v-for="version in versions" :key="version.id" :value="version.id">إصدار {{ version.number }}</option></select></label><button class="secondary" :disabled="loading || !left || !right">مقارنة</button></form>
    <p v-if="loading" role="status">جارٍ المقارنة…</p><p v-if="error" role="alert" class="notice">{{ error }}</p>
    <template v-if="result">
      <p v-if="result.byte_identical !== null" class="text-sm text-slate-300">{{ result.byte_identical ? 'البصمتان المسجلتان للملفين متطابقتان (SHA-256).' : 'البصمتان المسجلتان للملفين مختلفتان؛ هذا لا يقيس التشابه البصري.' }}</p>
      <template v-if="result.left.output?.media_type === 'image' && result.right.output?.media_type === 'image' && result.left.output?.preview_url && result.right.output?.preview_url">
        <div class="relative aspect-video overflow-hidden rounded-lg bg-slate-950" dir="ltr"><img :src="result.left.output.preview_url" alt="قبل" class="absolute inset-0 h-full w-full object-contain" /><img :src="result.right.output.preview_url" alt="بعد" class="absolute inset-0 h-full w-full object-contain" :style="{ clipPath: `inset(0 0 0 ${position}%)` }" /><div class="absolute inset-y-0 w-0.5 bg-cyan-300" :style="{ left: `${position}%` }" /></div><label class="field">موضع المقارنة<input v-model="position" type="range" min="0" max="100" /></label>
      </template>
      <div class="grid gap-4 sm:grid-cols-2"><article v-for="(side, index) in [result.left, result.right]" :key="index" class="rounded border border-slate-700 p-4"><h3 class="font-semibold">{{ index ? 'بعد' : 'قبل' }} · إصدار {{ side.version.number }}</h3><p class="my-2 whitespace-pre-wrap break-words" dir="auto">{{ side.version.changelog || 'لا توجد ملاحظات تغيير.' }}</p><template v-if="side.output"><p class="break-words text-sm" dir="auto">{{ side.output.original_filename }}</p><video v-if="side.output.media_type === 'video' && side.output.preview_url" :src="side.output.preview_url" controls preload="metadata" class="my-3 w-full" :aria-label="index ? 'بعد' : 'قبل'" /><a v-if="side.output.download_url" :href="side.output.download_url" class="mt-3 inline-block text-cyan-300">تنزيل الأصل</a></template><p v-else class="text-sm text-slate-400">لا يوجد مخرج متاح لحسابك.</p></article></div>
      <p class="text-sm text-slate-400">الأصول المضافة: {{ result.added_asset_ids.length }} · الأصول المستبعدة: {{ result.removed_asset_ids.length }}</p>
    </template>
  </section>
</template>
