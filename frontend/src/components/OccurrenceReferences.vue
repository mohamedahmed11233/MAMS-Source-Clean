<script setup>
import { ref, watch, onBeforeUnmount } from 'vue'
import { api } from '../services/api'
import { workflowError } from '../services/workflow'
const props = defineProps({ occurrence: [String, Number], canEdit: Boolean })
const references = ref([]), links = ref([]), selected = ref([]), error = ref(''), message = ref(''), busy = ref(false), page = ref(1), next = ref(false), linkPage = ref(1), linkNext = ref(false), auto = ref(false)
let sequence = 0
async function load(number = 1, suggestionPage = 1) {
  const current = ++sequence; busy.value = true; error.value = ''; selected.value = []; references.value = []; links.value = []
  try {
    const [source, suggestions, occurrence] = await Promise.all([api.get(`occurrences/${props.occurrence}/references/`, { params: { page: number } }), api.get('capture-links/', { params: { occurrence: props.occurrence, page: suggestionPage } }), api.get(`occurrences/${props.occurrence}/`)])
    if (current === sequence) { references.value = source.data.results; next.value = Boolean(source.data.next); page.value = number; links.value = suggestions.data.results; linkPage.value = suggestionPage; linkNext.value = Boolean(suggestions.data.next); auto.value = occurrence.data.auto_link_capture }
  } catch (failure) { if (current === sequence) error.value = workflowError(failure) }
  finally { if (current === sequence) busy.value = false }
}
async function act(url, data, patch = false) {
  busy.value = true; error.value = ''; message.value = ''
  try { await (patch ? api.patch(url, data) : api.post(url, data)); message.value = 'تم حفظ الإجراء مع الاحتفاظ بالملفات الأصلية.'; await load(page.value, linkPage.value) }
  catch (failure) { error.value = workflowError(failure) }
  finally { busy.value = false }
}
watch(() => props.occurrence, () => { message.value = ''; load() }, { immediate: true })
onBeforeUnmount(() => sequence++)
</script>
<template><section class="panel space-y-4"><h2 class="text-xl font-semibold">مراجع المجلد السابق وربط التصوير</h2><p class="text-sm text-slate-400">تُعاد الاستفادة من نفس الأصول ووسومها وتصنيفاتها. الاقتراح حسب يوم الالتقاط ليس دليلًا على ارتباط الملف بالمجلد.</p><p v-if="error" class="notice" role="alert">{{ error }}</p><p v-if="message" class="success" role="status">{{ message }}</p><p v-if="busy" role="status">جارٍ التحميل…</p><template v-else><h3 class="font-semibold">مراجع سابقة</h3><p v-if="!references.length" class="text-slate-400">لا توجد مراجع سابقة متاحة.</p><ul class="space-y-2"><li v-for="asset in references" :key="asset.id"><label class="flex items-start gap-2"><input v-if="canEdit" v-model="selected" type="checkbox" :value="asset.id" /><span><RouterLink :to="`/assets/${asset.id}`" class="text-cyan-300">{{ asset.original_filename }}</RouterLink><span class="block text-sm text-slate-400">{{ [...asset.tag_labels, ...asset.category_labels].map(label => label.name).join(' · ') }}</span></span></label></li></ul><button v-if="canEdit" class="secondary" :disabled="!selected.length" @click="act(`occurrences/${occurrence}/carry/`, { asset_ids: selected })">ربط المراجع المختارة</button><div class="flex gap-2"><button class="secondary" :disabled="page <= 1" @click="load(page-1, linkPage)">مراجع سابقة</button><button class="secondary" :disabled="!next" @click="load(page+1, linkPage)">مراجع تالية</button></div><h3 class="font-semibold">اقتراحات من تاريخ الالتقاط</h3><p v-if="!links.length" class="text-slate-400">لا توجد اقتراحات مسجلة حاليًا.</p><ul class="space-y-3"><li v-for="link in links" :key="link.id"><RouterLink :to="`/assets/${link.asset}`" class="text-cyan-300">{{ link.filename }}</RouterLink><span class="ms-3 text-sm">{{ { pending: 'بانتظار قرار', accepted: 'مرتبط', dismissed: 'مستبعد' }[link.status] }}</span><div v-if="canEdit && link.status === 'pending'" class="mt-2 flex gap-2"><button class="secondary" @click="act(`capture-links/${link.id}/accept/`, {})">ربط</button><button class="secondary" @click="act(`capture-links/${link.id}/dismiss/`, {})">استبعاد الاقتراح</button></div></li></ul><div class="flex gap-2"><button class="secondary" :disabled="linkPage <= 1" @click="load(page, linkPage-1)">اقتراحات سابقة</button><button class="secondary" :disabled="!linkNext" @click="load(page, linkPage+1)">اقتراحات تالية</button></div><label v-if="canEdit" class="flex items-start gap-3"><input :checked="auto" type="checkbox" @change="act(`occurrences/${occurrence}/`, { auto_link_capture: $event.target.checked }, true)" />السماح بالربط التلقائي لهذا اليوم إذا كانت هذا المجلد الوحيد المحتمل (من دون تعديل الملفات)</label></template></section></template>
