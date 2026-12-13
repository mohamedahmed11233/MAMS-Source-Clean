export const productionLabels = { planned: 'بانتظار التصوير', filmed: 'تم التصوير', editing: 'في المونتاج', ready: 'جاهز' }
export const approvalLabels = { pending: 'بانتظار المراجعة', approved: 'معتمد', rejected: 'مرفوض', changes_requested: 'مطلوب تعديلات' }
export const deliveryLabels = { pending: 'بانتظار التسليم', delivered: 'تم التسليم', cancelled: 'ملغى' }
export const activityLabels = { occurrence_generated: 'توليد مجلد', references_carried: 'ربط مراجع سابقة', capture_link_accepted: 'ربط أصل بتاريخ الالتقاط', capture_link_dismissed: 'استبعاد اقتراح ربط', production_changed: 'تحديث حالة الإنتاج', version_created: 'إنشاء إصدار', version_updated: 'تعديل مسودة', version_submitted: 'إرسال للمراجعة', review_recorded: 'تسجيل مراجعة', delivery_created: 'تسجيل طلب تسليم', delivery_delivered: 'تنفيذ التسليم', delivery_cancelled: 'إلغاء التسليم' }
export const dateLabel = value => value ? new Date(value).toLocaleString('ar-EG') : '—'
export function workflowError(error) {
  if (error.response?.status === 409) return 'تغيرت البيانات أثناء العمل. تم تحديث العرض؛ راجع الحالة قبل إعادة المحاولة.'
  if (error.response?.status === 403) return 'ليس لديك صلاحية لتنفيذ هذا الإجراء.'
  if (error.response?.status === 400) return 'تعذر تنفيذ الإجراء. تحقق من الحقول، واعتماد الإصدار وسلامة الملف الأصلي.'
  if (error.response?.status === 503) return 'قاعدة البيانات أو التخزين غير متاح حاليًا. حاول لاحقًا.'
  return 'تعذر الاتصال بالخادم. أعد المحاولة.'
}
