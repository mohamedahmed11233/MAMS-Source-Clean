<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useAuthStore } from '../stores/auth'
import { approvalLabels, activityLabels, dateLabel } from '../services/workflow'
import AssetPicker from './AssetPicker.vue'
import AppIcon from './AppIcon.vue'
import MediaUpload from './MediaUpload.vue'
import OccurrenceReferences from './OccurrenceReferences.vue'
import VersionComparison from './VersionComparison.vue'
import VersionReviewPanel from './VersionReviewPanel.vue'

const props = defineProps({
  active: String, projectId: Number, occurrenceId: Number, canEdit: Boolean,
  requiredSensitive: Boolean, workflow: { type: Object, required: true },
  initialSources: { type: Array, default: () => [] },
  persistVersions: Boolean,
  showReferences: { type: Boolean, default: true },
})
const emit = defineEmits(['page', 'sources-consumed'])
const auth = useAuthStore()
const versionForm = ref(null), changelog = ref(''), output = ref([]), sources = ref([])
const delivery = reactive({ version: '', recipient: '', kind: 'internal_presentation', notes: '' })
const deliveryStates = { pending: 'قيد الانتظار', delivered: 'تم التسليم', cancelled: 'ملغى' }
const approvedVersions = computed(() => [...new Map([
  ...props.workflow.versions, props.workflow.summary?.latest_approved_version,
].filter(item => item?.approval_status === 'approved').map(item => [item.id, item])).values()])
watch(() => props.initialSources, async assets => {
  if (!assets.length || !props.canEdit) return
  sources.value = [...assets]
  await nextTick()
  if (versionForm.value) versionForm.value.open = true
  emit('sources-consumed')
}, { immediate: true })
const page = (key, direction) => emit('page', key, direction)

async function createVersion() {
  if (!props.canEdit || !output.value.length) return
  const success = await props.workflow.act('versions/', {
    project: props.projectId, ...(props.occurrenceId ? { occurrence: props.occurrenceId } : {}),
    changelog: changelog.value, output_asset_id: output.value[0].id,
    asset_ids: sources.value.map(asset => asset.id),
  })
  if (success) {
    output.value = []; sources.value = []; changelog.value = ''
    if (versionForm.value) versionForm.value.open = false
  }
}
function submit(version) {
  if (props.canEdit) props.workflow.act(`versions/${version.id}/submit/`, { expected_revision: version.workflow_revision })
}
function review(version, data) {
  if (auth.isAdministrator) props.workflow.act(`versions/${version.id}/review/`, { expected_revision: version.workflow_revision, ...data })
}
async function createDelivery() {
  if (!props.canEdit || !approvedVersions.value.some(item => item.id === Number(delivery.version))) return
  if (await props.workflow.act('deliveries/', { ...delivery, version: Number(delivery.version) })) {
    delivery.version = ''; delivery.recipient = ''; delivery.notes = ''
  }
}
</script>

<template>
        <section v-if="persistVersions || active === 'versions'" v-show="active === 'versions'" id="project-panel-versions" role="tabpanel" aria-labelledby="project-tab-versions" class="project-versions">
          <div class="project-markers"><article v-for="[label, version] in [['آخر إصدار مرفوع', workflow.summary?.latest_uploaded_version], ['آخر إصدار معتمد', workflow.summary?.latest_approved_version], ['الإصدار المعروض للقيادة', workflow.summary?.presented_version]]" :key="label"><span class="project-muted">{{ label }}:</span><strong>{{ version ? `إصدار ${version.number}` : 'لا يوجد' }}</strong></article><button v-if="canEdit" class="mams-button mams-button-primary" @click="versionForm.open = !versionForm.open">نسخة جديدة<AppIcon name="add" /></button></div>
          <details v-if="canEdit" ref="versionForm" class="project-card project-version-form"><summary>إضافة إصدار جديد</summary><div class="project-form"><p class="project-muted">اختر مخرجًا من المكتبة أو ارفعه. بعد الإرسال للمراجعة، تتطلب التغييرات نسخة جديدة.</p><details><summary>رفع مخرج إلى المكتبة</summary><MediaUpload :required-sensitive="requiredSensitive" @uploaded="asset => output = [asset]" /></details><form class="project-form" aria-label="إصدار جديد" @submit.prevent="createVersion"><AssetPicker v-model="output" label="اختيار المخرج النهائي" /><AssetPicker v-model="sources" multiple label="اختيار الأصول المستخدمة" /><label>ما الذي تغير؟<textarea v-model="changelog" maxlength="20000" rows="2" /></label><button class="mams-button mams-button-primary" :disabled="workflow.busy || !output.length">حفظ إصدار جديد</button></form></div></details>
          <div v-if="!workflow.versions.length" class="project-card project-state"><AppIcon name="video_library" /><h2>لا توجد نسخ بعد</h2><p class="project-muted">{{ canEdit ? 'ابدأ بإضافة نسخة جديدة من ملفات المشروع.' : 'لم تُضف نسخ لهذا النطاق بعد.' }}</p><button v-if="canEdit" class="mams-button mams-button-primary" @click="versionForm.open = true">نسخة جديدة</button></div>
          <ol v-else class="project-card project-version-list"><li v-for="version in workflow.versions" :key="version.id"><div class="project-version-row"><div class="project-version-icon"><AppIcon name="movie_creation" /></div><div class="project-version-copy"><div class="project-actions"><h2>النسخة {{ version.number }}</h2><span class="project-muted">{{ version.created_by_username }} · {{ dateLabel(version.created_at) }}</span><span class="project-badge" :class="`is-${version.submitted_at ? version.approval_status : 'draft'}`">{{ version.submitted_at ? approvalLabels[version.approval_status] : 'مسودة' }}</span></div><p class="project-muted project-version-notes" dir="auto">{{ version.changelog || 'لا توجد ملاحظات تغيير.' }}</p></div><div class="project-actions"><RouterLink v-if="version.output_asset" :to="`/assets/${version.output_asset}`" class="mams-button">عرض</RouterLink><button v-if="canEdit && !version.submitted_at" class="mams-button" :disabled="workflow.busy" @click="submit(version)">إرسال للمراجعة</button></div></div><details class="project-review"><summary>{{ auth.isAdministrator && version.submitted_at ? 'مراجعة وسجل القرارات' : 'سجل المراجعة' }}</summary><VersionReviewPanel :version="version" :administrator="auth.isAdministrator" :busy="workflow.busy" @review="data => review(version, data)" /></details></li></ol>
          <nav v-if="workflow.pages.versions?.previous || workflow.pages.versions?.next" class="project-pagination" aria-label="صفحات الإصدارات"><button class="mams-button" :disabled="!workflow.pages.versions?.previous" @click="page('vpage', -1)">الإصدارات السابقة</button><button class="mams-button" :disabled="!workflow.pages.versions?.next" @click="page('vpage', 1)">الإصدارات التالية</button></nav>
          <details v-if="workflow.versions.length > 1" class="project-advanced"><summary>مقارنة النسخ</summary><VersionComparison :key="`${projectId}-${occurrenceId}`" :versions="workflow.versions" /></details><details v-if="occurrenceId && showReferences" class="project-advanced"><summary>مراجع المجلد وربط التصوير</summary><OccurrenceReferences :occurrence="occurrenceId" :can-edit="canEdit" /></details>
        </section>
        <section v-if="active === 'delivery'" id="project-panel-delivery" role="tabpanel" aria-labelledby="project-tab-delivery">
          <form v-if="canEdit" class="project-card project-form" aria-label="تسجيل تسليم" @submit.prevent="createDelivery"><h2>تسجيل تسليم</h2><p v-if="!approvedVersions.length" class="project-muted" role="status">لا توجد نسخة معتمدة للتسليم</p><fieldset :disabled="workflow.busy || !approvedVersions.length" class="project-form"><div class="project-form-columns"><label>النسخة المعتمدة<select v-model="delivery.version" required><option value="">اختر نسخة معتمدة</option><option v-for="version in approvedVersions" :key="version.id" :value="version.id">النسخة {{ version.number }}</option></select></label><label>المستلم<input v-model="delivery.recipient" maxlength="200" required /></label><label>نوع التسليم<select v-model="delivery.kind"><option value="internal_delivery">تسليم داخلي</option><option value="internal_presentation">عرض داخلي للقيادة</option></select></label></div><label>ملاحظات<textarea v-model="delivery.notes" maxlength="10000" rows="2" /></label><button class="mams-button mams-button-primary" :disabled="!delivery.version">تسجيل طلب التسليم</button></fieldset></form>
          <div v-if="!workflow.deliveries.length" class="project-card project-state"><h2>لا توجد عمليات تسليم مسجلة</h2><p v-if="!canEdit && !approvedVersions.length" class="project-muted">لا توجد نسخة معتمدة للتسليم</p></div><ul v-else class="project-card project-delivery-list"><li v-for="item in workflow.deliveries" :key="item.id"><div class="project-toolbar"><h2 dir="auto">{{ item.recipient }}</h2><span class="project-badge" :class="`is-${item.status}`">{{ deliveryStates[item.status] }}</span></div><p class="project-muted">{{ item.kind === 'internal_presentation' ? 'عرض داخلي للقيادة' : 'تسليم داخلي' }} · النسخة المعتمدة {{ item.version_number }}<span v-if="item.delivered_at"> · {{ dateLabel(item.delivered_at) }}</span></p><p v-if="item.notes" class="project-notes" dir="auto">{{ item.notes }}</p><div v-if="canEdit && item.status === 'pending'" class="project-actions"><button class="mams-button mams-button-primary" :disabled="workflow.busy" @click="workflow.act(`deliveries/${item.id}/complete/`, { expected_revision: item.workflow_revision })">إتمام</button><button class="mams-button" :disabled="workflow.busy" @click="workflow.act(`deliveries/${item.id}/cancel/`, { expected_revision: item.workflow_revision })">إلغاء</button></div></li></ul><nav v-if="workflow.pages.deliveries?.previous || workflow.pages.deliveries?.next" class="project-pagination" aria-label="صفحات التسليم"><button class="mams-button" :disabled="!workflow.pages.deliveries?.previous" @click="page('dpage', -1)">التسليم السابق</button><button class="mams-button" :disabled="!workflow.pages.deliveries?.next" @click="page('dpage', 1)">التسليم التالي</button></nav>
        </section>
        <section v-if="active === 'activity'" id="project-panel-activity" role="tabpanel" aria-labelledby="project-tab-activity" class="project-card"><h2>النشاط</h2><p v-if="!workflow.activities.length" class="project-state project-muted">لا يوجد نشاط مسجل</p><ol class="project-activity"><li v-for="item in workflow.activities" :key="item.id"><span><strong>{{ item.actor_username || 'النظام' }}</strong> · {{ activityLabels[item.action] || 'إجراء على سير العمل' }}</span><time :datetime="item.created_at">{{ dateLabel(item.created_at) }}</time></li></ol><nav v-if="workflow.pages.activities?.previous || workflow.pages.activities?.next" class="project-pagination" aria-label="صفحات النشاط"><button class="mams-button" :disabled="!workflow.pages.activities?.previous" @click="page('apage', -1)">النشاط السابق</button><button class="mams-button" :disabled="!workflow.pages.activities?.next" @click="page('apage', 1)">النشاط التالي</button></nav></section>
</template>
