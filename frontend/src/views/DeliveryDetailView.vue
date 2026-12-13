<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { api } from '../services/api'
import { workflowError } from '../services/workflow'
import { useAuthStore } from '../stores/auth'
import '../deliveries.css'
import '../delivery-detail.css'

const route = useRoute(), auth = useAuthStore()
const delivery = ref(null), project = ref(null), occurrence = ref(null), asset = ref(null)
const loading = ref(true), error = ref(''), retry = ref(0), mediaLoading = ref(false)
const previewError = ref(false), thumbnailError = ref(false)
const busy = ref(false), confirmation = ref(''), actionError = ref('')
const history = ref([]), historyPage = ref(1), historyNext = ref(false)
const historyLoading = ref(false), historyError = ref(false)
let generation = 0, historyRequest = 0

const statusLabels = { pending: 'قيد الانتظار', delivered: 'تم التسليم', cancelled: 'ملغى' }
const kindLabels = { internal_delivery: 'تسليم داخلي', internal_presentation: 'عرض داخلي للقيادة' }
const eventLabels = { delivery_created: 'تم إنشاء التسليم', delivery_delivered: 'تم إتمام التسليم', delivery_cancelled: 'تم إلغاء التسليم' }
const date = new Intl.DateTimeFormat('ar-EG', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Cairo' })
const listLink = computed(() => ({ name: 'deliveries', query: route.query }))
const canManage = computed(() => delivery.value?.status === 'pending' && ['administrator', 'editor'].includes(auth.user?.role))
const creator = computed(() => history.value.find(event => event.action === 'delivery_created')?.actor_username
  || (delivery.value?.created_by === auth.user?.id ? auth.user?.username : null)
  || (delivery.value?.created_by ? `مستخدم #${delivery.value.created_by}` : '—'))
const previewKind = computed(() => !previewError.value && asset.value?.preview_url
  && ['video', 'image'].includes(asset.value.media_type) ? asset.value.media_type : null)
const thumbnail = computed(() => !thumbnailError.value && asset.value?.thumbnail_url || undefined)
const fileFacts = computed(() => {
  const file = asset.value
  if (!file) return []
  const facts = []
  if (file.size_bytes != null) {
    const unit = file.size_bytes >= 1024 ** 3 ? 3 : file.size_bytes >= 1024 ** 2 ? 2 : file.size_bytes >= 1024 ? 1 : 0
    facts.push(`${(file.size_bytes / 1024 ** unit).toLocaleString('ar-EG', { maximumFractionDigits: 2 })} ${['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت'][unit]}`)
  }
  const extension = file.original_filename.match(/\.([^.]+)$/)?.[1]
  if (extension) facts.push(extension.toUpperCase())
  if (file.width && file.height) facts.push(`${file.width}×${file.height}`)
  return facts
})

function workflowLink(occurrenceId) {
  return { name: 'project-workflow', params: { id: delivery.value.project },
    query: { tab: 'delivery', ...(occurrenceId && { occurrence: occurrenceId }) } }
}

async function related(path) {
  try { return (await api.get(path)).data } catch { return null }
}

watch([() => route.params.id, () => auth.user, retry], async ([id], _, onCleanup) => {
  const current = ++generation
  onCleanup(() => { generation++ })
  delivery.value = project.value = occurrence.value = asset.value = null
  previewError.value = thumbnailError.value = busy.value = false
  actionError.value = confirmation.value = error.value = ''
  history.value = []
  historyPage.value = 1
  historyNext.value = historyLoading.value = historyError.value = false
  mediaLoading.value = false
  loading.value = true
  try {
    const { data } = await api.get(`deliveries/${id}/`)
    if (current !== generation) return
    delivery.value = data
  } catch (failure) {
    if (current === generation) error.value = [403, 404].includes(failure.response?.status)
      ? 'التسليم غير متاح.' : 'تعذر تحميل تفاصيل التسليم.'
    return
  } finally {
    if (current === generation) loading.value = false
  }
  const item = delivery.value
  mediaLoading.value = true
  void loadHistory()
  const [projectData, occurrenceData, output] = await Promise.all([
    related(`projects/${item.project}/`),
    item.occurrence ? related(`occurrences/${item.occurrence}/`) : null,
    related(`versions/${item.version}/`).then(version => version?.output_asset ? related(`assets/${version.output_asset}/`) : null),
  ])
  if (current !== generation) return
  project.value = projectData
  occurrence.value = occurrenceData
  asset.value = output
  mediaLoading.value = false
}, { immediate: true })

async function loadHistory(page = 1) {
  const current = generation, request = ++historyRequest
  const { id, version } = delivery.value
  historyLoading.value = true
  historyError.value = false
  try {
    const { data } = await api.get('workflow-activities/', { params: { version, page } })
    if (current !== generation || request !== historyRequest) return
    const events = data.results.filter(event => Object.hasOwn(eventLabels, event.action) && event.details?.delivery === id)
    history.value = page === 1 ? events : [...history.value, ...events.filter(event => !history.value.some(entry => entry.id === event.id))]
    historyNext.value = Boolean(data.next)
    historyPage.value = page
  } catch {
    if (current === generation && request === historyRequest) historyError.value = true
  } finally {
    if (current === generation && request === historyRequest) historyLoading.value = false
  }
}

async function finish() {
  if (!canManage.value || busy.value || !confirmation.value) return
  const current = generation, { id, workflow_revision } = delivery.value
  const command = confirmation.value
  busy.value = true
  actionError.value = ''
  try {
    const { data } = await api.post(`deliveries/${id}/${command}/`, { expected_revision: workflow_revision })
    if (current !== generation) return
    delivery.value = data
    confirmation.value = ''
    historyNext.value = false
    await loadHistory()
  } catch (failure) {
    if (current !== generation) return
    const status = failure.response?.status
    if (status === 409) {
      confirmation.value = ''
      const fresh = await related(`deliveries/${id}/`)
      if (current !== generation) return
      if (fresh) {
        delivery.value = fresh
        actionError.value = failure.response?.data?.detail?.startsWith?.('The approval changed.')
          ? 'تغير اعتماد النسخة. لإتمام التسليم بعد اعتمادها، ألغِ الطلب الحالي وسجّل طلبًا جديدًا.'
          : workflowError(failure)
        historyNext.value = false
        await loadHistory()
      } else {
        delivery.value = asset.value = null
        error.value = 'تعذر تحديث تفاصيل التسليم. أعد تحميلها قبل تنفيذ أي إجراء.'
      }
    } else if (status === 404 || status === 403) {
      confirmation.value = ''
      actionError.value = 'تعذر تنفيذ الإجراء. قد تكون صلاحية تعديل هذا التسليم غير متاحة.'
    } else {
      actionError.value = workflowError(failure)
    }
  } finally {
    if (current === generation) busy.value = false
  }
}
</script>

<template>
  <section class="delivery-detail" :aria-busy="loading">
    <nav class="delivery-detail-breadcrumb" aria-label="مسار التنقل">
      <RouterLink :to="listLink">التسليمات</RouterLink>
      <template v-if="delivery"><span aria-hidden="true">‹</span><span aria-current="page">تسليم <bdi>#{{ delivery.id }}</bdi></span></template>
    </nav>
    <p v-if="loading" class="delivery-detail-card delivery-detail-state" role="status">جارٍ تحميل تفاصيل التسليم…</p>
    <div v-else-if="error" class="delivery-detail-card delivery-detail-state">
      <p role="alert">{{ error }}</p>
      <button class="mams-button" type="button" @click="retry++">إعادة المحاولة</button>
    </div>
    <template v-else-if="delivery">
      <header class="delivery-detail-heading">
        <div class="delivery-detail-title">
          <h1>تسليم إلى <bdi>{{ delivery.recipient }}</bdi></h1>
          <span class="deliveries-status" :class="`is-${delivery.status}`">{{ statusLabels[delivery.status] }}</span>
          <span class="deliveries-kind">{{ kindLabels[delivery.kind] }}</span>
          <span v-if="project?.is_sensitive || asset?.is_sensitive" class="delivery-detail-sensitive">حساس</span>
        </div>
        <div v-if="canManage" class="delivery-detail-actions">
          <button type="button" class="mams-button delivery-detail-danger" :disabled="busy" @click="confirmation = 'cancel'; actionError = ''">إلغاء التسليم</button>
          <button type="button" class="mams-button mams-button-primary" :disabled="busy" @click="confirmation = 'complete'; actionError = ''">إتمام التسليم</button>
        </div>
      </header>
      <div v-if="canManage && confirmation" class="delivery-detail-card delivery-detail-confirm" role="group" aria-label="تأكيد إجراء التسليم">
        <p>{{ confirmation === 'complete' ? 'هل تريد تسجيل إتمام هذا التسليم؟' : 'هل تريد إلغاء طلب التسليم؟' }}</p>
        <button type="button" class="mams-button mams-button-primary" :disabled="busy" @click="finish">{{ busy ? 'جارٍ الحفظ…' : 'تأكيد' }}</button>
        <button type="button" class="mams-button" :disabled="busy" @click="confirmation = ''; actionError = ''">رجوع</button>
      </div>
      <p v-if="actionError" class="mams-error" role="alert">{{ actionError }}</p>

      <div class="delivery-detail-columns">
        <section class="delivery-detail-card delivery-detail-output" aria-labelledby="delivery-output-title" :aria-busy="mediaLoading">
          <header><h2 id="delivery-output-title"><AppIcon name="movie_creation" /> النسخة المسلّمة</h2></header>
          <div class="delivery-detail-output-body">
            <div class="delivery-detail-preview">
              <video v-if="previewKind === 'video'" :src="asset.preview_url" :poster="thumbnail" controls preload="metadata" :aria-label="asset.original_filename" @error="previewError = true" />
              <img v-else-if="previewKind === 'image'" :src="asset.preview_url" :alt="asset.original_filename" @error="previewError = true" />
              <template v-else>
                <img v-if="thumbnail" :src="thumbnail" alt="" @error="thumbnailError = true" />
                <p role="status" :class="{ 'over-preview': thumbnail }">
                  {{ mediaLoading ? 'جارٍ تحميل النسخة…' : previewError ? 'تعذر تشغيل المعاينة.' : asset ? 'المعاينة غير متاحة.' : 'ملف النسخة غير متاح.' }}
                </p>
              </template>
            </div>
            <div class="delivery-detail-file">
              <div class="delivery-detail-file-heading">
                <strong v-if="asset" dir="auto">{{ asset.original_filename }}</strong>
                <div class="delivery-detail-badges">
                  <span class="deliveries-version">النسخة {{ delivery.version_number }}</span>
                  <span v-if="delivery.approval" class="deliveries-status is-delivered">معتمدة عند تسجيل التسليم</span>
                </div>
              </div>
              <div v-if="asset" class="delivery-detail-file-footer">
                <span v-if="fileFacts.length" class="delivery-detail-muted">{{ fileFacts.join(' • ') }}</span>
                <div class="delivery-detail-actions">
                  <RouterLink class="delivery-detail-link" :to="{ name: 'asset-detail', params: { id: asset.id } }">فتح تفاصيل الملف</RouterLink>
                  <a v-if="asset.download_url" class="mams-button" :href="asset.download_url">تنزيل</a>
                </div>
              </div>
            </div>
          </div>
        </section>

        <div class="delivery-detail-side">
          <section class="delivery-detail-card" aria-labelledby="delivery-info-title">
            <header><h2 id="delivery-info-title"><AppIcon name="description" /> معلومات التسليم</h2></header>
            <dl class="delivery-detail-info">
              <div><dt>المستلم</dt><dd dir="auto">{{ delivery.recipient }}</dd></div>
              <div><dt>النوع</dt><dd>{{ kindLabels[delivery.kind] }}</dd></div>
              <div><dt>المشروع</dt><dd><RouterLink class="delivery-detail-link" :to="workflowLink()" dir="auto">{{ project?.name || `المشروع #${delivery.project}` }}</RouterLink></dd></div>
              <div v-if="delivery.occurrence"><dt>المجلد</dt><dd><RouterLink class="delivery-detail-link" :to="workflowLink(delivery.occurrence)" dir="auto">{{ occurrence?.title || `المجلد #${delivery.occurrence}` }}</RouterLink></dd></div>
              <div><dt>النسخة</dt><dd>النسخة {{ delivery.version_number }}</dd></div>
              <div><dt>ملاحظات</dt><dd class="delivery-detail-notes" dir="auto">{{ delivery.notes || '—' }}</dd></div>
              <div><dt>تاريخ الإنشاء</dt><dd><time v-if="delivery.created_at" :datetime="delivery.created_at">{{ date.format(new Date(delivery.created_at)) }}</time><span v-else>—</span></dd></div>
              <div><dt>أنشأه</dt><dd dir="auto">{{ creator }}</dd></div>
              <div v-if="delivery.delivered_at"><dt>تاريخ التسليم</dt><dd><time :datetime="delivery.delivered_at">{{ date.format(new Date(delivery.delivered_at)) }}</time></dd></div>
            </dl>
          </section>
          <p class="delivery-detail-card delivery-detail-note">يسجّل إتمام التسليم داخل النظام فقط، ونقل الملف يتم خارجه.</p>
        </div>
      </div>

      <section class="delivery-detail-card delivery-detail-history" aria-labelledby="delivery-history-title" :aria-busy="historyLoading">
        <header><h2 id="delivery-history-title">سجل التسليم</h2></header>
        <ol v-if="history.length">
          <li v-for="event in history" :key="event.id">
            <div><strong>{{ eventLabels[event.action] }}</strong><time :datetime="event.created_at">{{ date.format(new Date(event.created_at)) }}</time></div>
            <p v-if="event.actor_username">بواسطة <bdi>{{ event.actor_username }}</bdi></p>
          </li>
        </ol>
        <p v-if="historyLoading" role="status">جارٍ تحميل السجل…</p>
        <div v-else-if="historyError" class="delivery-detail-history-state">
          <p role="alert">تعذر تحميل سجل التسليم.</p>
          <button type="button" class="mams-button" @click="loadHistory(historyNext ? historyPage + 1 : 1)">إعادة المحاولة</button>
        </div>
        <p v-else-if="!history.length">{{ historyNext ? 'لا توجد أحداث لهذا التسليم في الصفحات المحمّلة.' : 'لا توجد أحداث مسجلة لهذا التسليم.' }}</p>
        <button v-if="historyNext && !historyError" type="button" class="mams-button delivery-detail-history-more" :disabled="historyLoading" @click="loadHistory(historyPage + 1)">تحميل أحداث أقدم</button>
      </section>
    </template>
  </section>
</template>
