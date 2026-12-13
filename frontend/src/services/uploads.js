import { api } from './api'

function sessionProblem(message) {
  const error = new Error(message)
  error.restartRequired = true
  return error
}

function receivingSession(item, session) {
  item.sessionState = session.state
  if (session.state !== 'receiving') throw sessionProblem('جلسة الرفع غير قابلة للاستكمال. أزل الملف من القائمة وأعد اختياره.')
  if (session.expires_at && new Date(session.expires_at).getTime() <= Date.now()) {
    throw sessionProblem('انتهت صلاحية جلسة الرفع. أزل الملف من القائمة وأعد اختياره.')
  }
  if (session.expected_size != null && session.expected_size !== item.file.size) {
    throw sessionProblem('حجم الملف لا يطابق جلسة الرفع. أعد اختيار الملف الأصلي.')
  }
  if (!Number.isSafeInteger(session.offset) || session.offset < 0 || session.offset > item.file.size) {
    throw new Error('تعذر تأكيد الجزء المحفوظ من الملف. أعد المحاولة.')
  }
}

function acknowledge(item, offset, onProgress) {
  item.acknowledgedBytes = offset
  item.progressKnown = true
  onProgress(Math.round(offset / item.file.size * 100))
}

export function uploadError(error) {
  if (error.restartRequired || error.message?.match(/[\u0600-\u06ff]/)) return error.message
  const status = error.response?.status, data = error.response?.data || {}
  if (status === 400 && data.capture_date) return 'تحقق من تاريخ ووقت الالتقاط.'
  if (status === 400 && (data.tag_ids || data.category_ids)) return 'أحد الوسوم أو التصنيفات غير متاح. حدّث الاختيار وأعد المحاولة.'
  return status === 413 ? 'الطلب يتجاوز حدود الرفع المسموحة. راجع حجم الملف وحدود الجلسة.'
    : status === 400 ? 'تعذر قبول الملف. تحقق من سلامته ونوعه والبيانات المدخلة.'
      : status === 403 ? 'لا توجد صلاحية للرفع، أو انتهت الجلسة. تحقق من حسابك.'
        : status === 404 ? 'جلسة الرفع أو الأصل غير متاح. تحقق من صلاحياتك وأعد المحاولة.'
          : status === 409 ? 'تغيرت جلسة الرفع. أعد المحاولة لاستكمال الجزء المحفوظ على الخادم.'
            : status === 503 ? 'التخزين غير متاح أو تعذر الاتصال بالخدمة. أعد المحاولة دون حذف الملف الأصلي.'
              : 'انقطع الاتصال. أعد المحاولة؛ سيُقرأ الجزء المحفوظ قبل استكمال الرفع.'
}

export async function sendFile(item, limits, options, onProgress) {
  if (!item.file.size || item.file.size > limits.max_file_bytes) throw new Error('حجم الملف غير مسموح أو يتجاوز الحد المسموح.')
  item.restartRequired = false
  // The multipart parser also caps total bytes, even for a single-file request.
  const directLimit = Math.min(limits.max_direct_bytes, limits.chunk_bytes, limits.max_bulk_bytes ?? limits.max_direct_bytes)
  if (item.file.size <= directLimit && !item.sessionId) {
    item.progressMode = 'transport'; item.progressKnown = false
    const data = new FormData()
    data.append('file', item.file)
    data.append('is_sensitive', String(Boolean(options.is_sensitive)))
    if (options.notes) data.append('notes', options.notes)
    if (options.capture_date) data.append('capture_date', options.capture_date)
    for (const key of ['tag_ids', 'category_ids']) for (const id of options[key] || []) data.append(key, String(id))
    const result = await api.post('assets/upload/', data, {
      timeout: 0,
      onUploadProgress: event => {
        item.progressKnown = Boolean(event.total)
        onProgress(event.total ? Math.min(100, Math.round(event.loaded / event.total * 100)) : null)
      },
    })
    onProgress(100)
    return result.data
  }
  item.progressMode = 'acknowledged'; item.progressKnown = false
  if (!item.sessionId) {
    item.uploadOptions = { ...options, tag_ids: [...(options.tag_ids || [])], category_ids: [...(options.category_ids || [])] }
    const { data } = await api.post('uploads/', {
      filename: item.file.name, size: item.file.size, ...item.uploadOptions,
    })
    item.sessionId = data.id
  }
  let session
  try { ({ data: session } = await api.get(`uploads/${item.sessionId}/`)) }
  catch (error) {
    if (error.response?.status === 404) throw sessionProblem('جلسة الرفع غير متاحة. أزل الملف وأعد اختياره بعد التحقق من صلاحياتك.')
    throw error
  }
  item.sessionState = session.state
  if (session.state === 'complete') {
    const { data } = await api.post(`uploads/${item.sessionId}/complete/`, {}, { timeout: 0 })
    onProgress(100)
    return data
  }
  receivingSession(item, session)
  acknowledge(item, session.offset, onProgress)
  while (session.offset < item.file.size) {
    const offset = session.offset
    const piece = item.file.slice(offset, offset + limits.chunk_bytes)
    try {
      const { data } = await api.patch(`uploads/${item.sessionId}/`, piece, {
        headers: { 'Content-Type': 'application/octet-stream', 'Upload-Offset': String(offset) }, timeout: 0,
      })
      // A stalled or malformed acknowledgment must not create an endless resend loop.
      if (!Number.isSafeInteger(data.offset) || data.offset !== offset + piece.size) throw new Error('تعذر تأكيد حفظ الجزء المرسل. أعد المحاولة.')
      session = data
      acknowledge(item, session.offset, onProgress)
    } catch (error) {
      if (error.response?.status === 409) {
        try {
          const { data } = await api.get(`uploads/${item.sessionId}/`)
          item.sessionState = data.state
          if (data.state !== 'complete') receivingSession(item, data)
          if (Number.isSafeInteger(data.offset)) acknowledge(item, data.offset, onProgress)
        } catch (refreshError) { if (refreshError.restartRequired) throw refreshError }
      }
      throw error // Only the user's retry starts another transfer attempt.
    }
  }
  const { data } = await api.post(`uploads/${item.sessionId}/complete/`, {}, { timeout: 0 })
  item.sessionState = 'complete'
  onProgress(100)
  return data
}
