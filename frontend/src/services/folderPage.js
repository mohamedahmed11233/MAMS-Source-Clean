import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

export const pendingMedia = asset => ['pending', 'processing'].includes(asset?.processing_status)
export const failedMedia = asset => ['failed', 'queue_failed'].includes(asset?.processing_status)

export function folderError(error, path) {
  const status = error.response?.status
  return {
    path: `/api/${path.split('?')[0]}`, status,
    message: status === 403 ? 'حسابك لا يملك صلاحية لهذا الإجراء.'
      : status === 404 ? 'هذا العنصر غير متاح أو لم يعد موجودًا.'
        : status === 409 ? 'الحالة اتغيّرت أثناء العمل. راجع القيمة المحدّثة وحاول مرة أخرى.'
          : status >= 500 ? 'حصل خطأ في الخادم. حاول مرة أخرى.'
            : status ? 'تعذّر تنفيذ الطلب. راجع البيانات وحاول مرة أخرى.'
              : 'تعذّر الاتصال بالخادم. تحقق من الاتصال وحاول مرة أخرى.',
  }
}

export function mediaSize(bytes) {
  if (bytes == null) return '—'
  const units = ['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت', 'تيرابايت']
  let value = bytes, unit = 0
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++ }
  return `${value.toLocaleString('ar-EG', { maximumFractionDigits: 1 })} ${units[unit]}`
}

export function mediaDuration(seconds) {
  const total = Math.floor(Number(seconds))
  return [Math.floor(total / 3600), Math.floor(total / 60) % 60, total % 60]
    .slice(total < 3600 ? 1 : 0).map(value => String(value).padStart(2, '0')).join(':')
}

export const mediaTypes = { image: 'صورة', video: 'فيديو', audio: 'صوت', project_file: 'ملف إنتاج' }
export const mediaIcons = { image: 'image', video: 'movie_creation', audio: 'graphic_eq', project_file: 'description' }

// One timer per visible region. The caller supplies the current IDs, so filters,
// terminal states and changes in tab visibility do not leave stale tasks queued.
export function useFolderPolling(ids, refresh, { maxRequests = 12, maxPerRound = 1 } = {}) {
  const waiting = ref(false), exhausted = ref(false)
  let timer, inFlight = false, stopped = false, failures = 0, requests = 0, offset = 0, generation = 0
  const unique = () => [...new Set(ids())]
  function schedule() {
    clearTimeout(timer)
    if (stopped || inFlight || document.hidden || !unique().length || exhausted.value) return
    timer = setTimeout(cycle, Math.min(3000 * (2 ** failures), 30000))
  }
  async function cycle() {
    if (stopped || document.hidden || inFlight) return
    const candidates = unique()
    if (!candidates.length) return
    const slice = Array.from({ length: Math.min(maxPerRound, candidates.length, maxRequests - requests) },
      (_, index) => candidates[(offset + index) % candidates.length])
    if (!slice.length) return
    const current = generation
    offset += slice.length; requests += slice.length; inFlight = true
    try {
      await refresh(slice, () => !stopped && current === generation)
      if (current === generation) { failures = 0; waiting.value = false }
    } catch {
      if (current === generation) { failures++; waiting.value = true }
    } finally {
      inFlight = false
      exhausted.value = requests >= maxRequests
      schedule()
    }
  }
  function restart() {
    generation++; failures = 0; requests = 0; offset = 0
    waiting.value = false; exhausted.value = false
    schedule()
  }
  watch(() => unique().join(','), schedule)
  onMounted(() => { document.addEventListener('visibilitychange', schedule); schedule() })
  onBeforeUnmount(() => { stopped = true; generation++; clearTimeout(timer); document.removeEventListener('visibilitychange', schedule) })
  return { waiting, exhausted, restart }
}
