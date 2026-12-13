import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { api } from '../services/api'

export function useAssetDetails() {
  const route = useRoute(), router = useRouter(), auth = useAuthStore()
  const asset = ref(null), loading = ref(false), error = ref(''), previewError = ref(false)
  const related = ref([]), relatedPage = ref(1), relatedNext = ref(false), relatedCount = ref(null), relatedBusy = ref(false), relatedError = ref('')
  const tab = ref('links'), editing = ref(false), confirmRecycle = ref(false), recycling = ref(false), recycleError = ref('')
  const actionBusy = ref(false), actionError = ref(''), notice = ref(''), refreshError = ref('')
  let sequence = 0, relatedSequence = 0, refreshSequence = 0, timer
  const canEdit = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
  const fileAttached = computed(() => Boolean(asset.value?.processing_status && asset.value.processing_status !== 'no_file'))
  const canProcess = computed(() => canEdit.value && ['ready', 'failed', 'queue_failed'].includes(asset.value?.processing_status))
  function schedulePoll() {
    clearTimeout(timer)
    if (['pending', 'processing'].includes(asset.value?.processing_status)) timer = setTimeout(() => refreshDetails(), 3000)
  }
  async function refreshDetails() {
    const current = sequence, refresh = ++refreshSequence, id = route.params.id
    clearTimeout(timer)
    refreshError.value = ''
    try {
      const { data } = await api.get(`assets/${id}/`)
      if (current !== sequence || refresh !== refreshSequence) return false
      if (data.preview_url !== asset.value?.preview_url) previewError.value = false
      asset.value = data; schedulePoll(); return true
    } catch { if (current === sequence && refresh === refreshSequence) refreshError.value = 'تعذر تحديث بيانات الملف. أعد المحاولة.'; return false }
  }
  async function loadRelated(page = 1) {
    const current = ++relatedSequence, id = route.params.id
    relatedBusy.value = true; relatedError.value = ''; related.value = []
    try {
      const { data } = await api.get(`assets/${id}/related/`, { params: { page, page_size: 6 } })
      if (current === relatedSequence) { related.value = data.results; relatedPage.value = page; relatedNext.value = Boolean(data.next); relatedCount.value = data.count }
    } catch { if (current === relatedSequence) { relatedCount.value = null; relatedError.value = 'تعذر تحميل الأصول المرتبطة.' } }
    finally { if (current === relatedSequence) relatedBusy.value = false }
  }
  async function load() {
    const current = ++sequence, id = route.params.id
    relatedSequence++; refreshSequence++; clearTimeout(timer)
    loading.value = true; error.value = ''; asset.value = null; related.value = []; relatedNext.value = false; relatedPage.value = 1; relatedCount.value = null; relatedError.value = ''; previewError.value = false
    editing.value = false; confirmRecycle.value = false; recycling.value = false; recycleError.value = ''; actionBusy.value = false; actionError.value = ''; notice.value = ''; refreshError.value = ''; tab.value = 'links'
    try {
      const { data } = await api.get(`assets/${id}/`)
      if (current !== sequence) return
      asset.value = data; loadRelated(); schedulePoll()
    } catch (failure) { if (current === sequence) error.value = failure.response?.status === 404 ? 'الأصل غير موجود أو غير متاح لحسابك.' : 'تعذر تحميل تفاصيل الأصل.' }
    finally { if (current === sequence) loading.value = false }
  }
  async function recycle() {
    if (recycling.value) return
    const current = sequence, id = route.params.id
    recycling.value = true; recycleError.value = ''
    try { await api.delete(`assets/${id}/`); if (current === sequence) await router.push('/library') }
    catch { if (current === sequence) recycleError.value = 'تعذر نقل الأصل لسلة المحذوفات. تحقق من صلاحياتك وأعد المحاولة.' }
    finally { if (current === sequence) recycling.value = false }
  }
  async function mediaAction(action) {
    if (actionBusy.value) return
    const current = sequence, id = route.params.id
    actionBusy.value = true; actionError.value = ''; notice.value = ''
    try {
      const { data } = await api.post(`assets/${id}/${action}/`)
      if (current !== sequence) return
      notice.value = action === 'verify' ? data.matches ? 'اجتاز الملف فحص السلامة.' : 'لم يجتز الملف فحص السلامة.' : 'تم إرسال طلب المعالجة. تابع الحالة الفعلية أدناه.'
      if (action === 'process') asset.value = { ...asset.value, ...data }
      await refreshDetails()
    } catch (failure) {
      if (current === sequence) actionError.value = failure.response?.status === 409 ? 'العملية متعارضة مع الحالة الحالية. حدّث بيانات الملف قبل المحاولة.' : [403, 404].includes(failure.response?.status) ? 'العملية غير متاحة لحسابك أو للملف الحالي.' : 'تعذر تنفيذ العملية. حاول مجددًا.'
    } finally { if (current === sequence) actionBusy.value = false }
  }
  async function saved(id) {
    if (id !== asset.value?.id) return
    editing.value = false; notice.value = 'تم حفظ بيانات الملف.'
    if (await refreshDetails()) loadRelated()
  }
  async function retryPreview() { if (await refreshDetails()) previewError.value = false }
  watch(() => route.params.id, load, { immediate: true })
  onBeforeUnmount(() => { sequence++; relatedSequence++; clearTimeout(timer) })
  return { asset, loading, error, previewError, related, relatedPage, relatedNext, relatedCount, relatedBusy, relatedError, tab, editing, confirmRecycle, recycling, recycleError, actionBusy, actionError, notice, refreshError, canEdit, fileAttached, canProcess, load, refreshDetails, loadRelated, recycle, mediaAction, saved, retryPreview }
}
