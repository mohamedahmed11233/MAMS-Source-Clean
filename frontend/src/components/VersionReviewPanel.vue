<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../services/api'
import { approvalLabels, dateLabel } from '../services/workflow'
const props = defineProps({ version: Object, administrator: Boolean, busy: Boolean })
const emit = defineEmits(['review'])
const status = ref('approved'), comment = ref(''), open = ref(false), reviews = ref([]), loading = ref(false), error = ref(''), page = ref(1), next = ref(false)
let sequence = 0
async function load(number = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; page.value = number
  try {
    const { data } = await api.get(`versions/${props.version.id}/reviews/`, { params: { page: number } })
    if (current === sequence) { reviews.value = data.results; next.value = Boolean(data.next) }
  } catch { if (current === sequence) error.value = 'تعذر تحميل سجل المراجعة.' }
  finally { if (current === sequence) loading.value = false }
}
watch(() => props.version.workflow_revision, () => { status.value = props.version.approval_status === 'pending' ? 'approved' : 'pending'; comment.value = ''; if (open.value) load() }, { immediate: true })
onBeforeUnmount(() => sequence++)
</script>
<template>
  <div class="mt-4 space-y-3">
    <form v-if="administrator && version.submitted_at" class="space-y-3 border-t border-slate-700 pt-4" aria-label="مراجعة الإصدار" @submit.prevent="emit('review', { status, comment })">
      <label class="field">قرار المراجعة<select v-model="status" :disabled="busy"><template v-if="version.approval_status === 'pending'"><option value="approved">اعتماد</option><option value="rejected">رفض</option><option value="changes_requested">طلب تعديلات</option></template><option v-else value="pending">إعادة فتح المراجعة</option></select></label>
      <label class="field">تعليق المراجع<textarea v-model="comment" maxlength="10000" :disabled="busy" class="rounded border border-slate-600 bg-slate-950 p-3" /></label><button class="primary" :disabled="busy">تسجيل القرار</button>
    </form>
    <button type="button" class="secondary" :aria-expanded="open" @click="open = !open; open && load()">سجل المراجعة</button>
    <div v-if="open"><p v-if="loading" role="status">جارٍ التحميل…</p><p v-else-if="error" role="alert">{{ error }}</p><template v-else><p v-if="!reviews.length" class="text-slate-400">لا توجد مراجعات مسجلة.</p><ol class="space-y-3"><li v-for="review in reviews" :key="review.id" class="border-s-2 border-slate-700 ps-3"><strong>{{ approvalLabels[review.status] }}</strong><p class="text-sm text-slate-400">{{ review.reviewer_username }} · {{ dateLabel(review.reviewed_at) }}</p><p class="whitespace-pre-wrap break-words" dir="auto">{{ review.comment }}</p></li></ol><div v-if="reviews.length" class="mt-3 flex gap-2"><button type="button" class="secondary" :disabled="page <= 1" @click="load(page - 1)">السابق</button><button type="button" class="secondary" :disabled="!next" @click="load(page + 1)">التالي</button></div></template></div>
  </div>
</template>
