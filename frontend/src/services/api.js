import axios from 'axios'

export const api = axios.create({
  baseURL: '/api/', timeout: 10000, withCredentials: true,
  headers: { Accept: 'application/json' },
})

let csrfToken = null
export function setCsrfToken(token) { csrfToken = token }
let sessionExpired = () => {}
export function setSessionExpiredHandler(handler) { sessionExpired = handler }

api.interceptors.request.use(async config => {
  if (!['get', 'head', 'options'].includes((config.method || 'get').toLowerCase())) {
    if (!csrfToken) {
      const { data } = await api.get('auth/session/')
      csrfToken = data.csrfToken
    }
    config.headers['X-CSRFToken'] = csrfToken
  }
  return config
})

api.interceptors.response.use(response => response, error => {
  if (error.response?.data?.code === 'not_authenticated') {
    csrfToken = null
    sessionExpired()
  }
  return Promise.reject(error)
})

export const roleLabels = { administrator: 'مدير النظام', editor: 'محرر', viewer: 'مشاهد' }

export function formError(error) {
  if (error.response?.status === 403) return 'ليس لديك إذن لتنفيذ هذا الإجراء، أو انتهت الجلسة. أعد تسجيل الدخول عند الحاجة.'
  if (error.response?.status === 400) {
    const data = error.response.data || {}
    const detail = String(data.detail || '')
    if (detail.includes('another administrator')) return 'اطلب من مدير آخر تغيير دورك أو تعطيل حسابك.'
    if (detail.includes('active administrator')) return 'يجب الإبقاء على مدير نظام نشط واحد على الأقل.'
    if (data.old_password) return 'كلمة المرور الحالية غير صحيحة.'
    if (data.new_password) return 'كلمة المرور الجديدة لا تستوفي شروط الأمان. اختر عبارة أطول وغير شائعة.'
    if (data.password) return 'تحقق من كلمة المرور الأولية وشروط الأمان.'
    if (data.username) return 'اسم المستخدم غير صالح أو مستخدم بالفعل.'
    if (data.email) return 'أدخل بريدًا إلكترونيًا صالحًا.'
    return 'تعذر حفظ البيانات. تحقق من الحقول المدخلة وصلاحيات الحساب.'
  }
  return 'تعذر الاتصال بالخادم. حاول مجددًا.'
}
