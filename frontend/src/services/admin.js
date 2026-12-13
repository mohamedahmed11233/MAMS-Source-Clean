export const adminSections = {
  overview: { label: 'نظرة عامة' },
  users: { label: 'إدارة المستخدمين', icon: 'group', description: 'الحسابات والأدوار وحالة التفعيل' },
  permissions: { label: 'صلاحيات العناصر', icon: 'shield', description: 'إدارة منح العرض والمعاينة والتنزيل والتعديل' },
  categories: { label: 'التصنيفات', icon: 'video_library', description: 'تنظيم الأصول الإعلامية ضمن بنية موحدة' },
  tags: { label: 'الوسوم', icon: 'description', description: 'الكلمات المفتاحية للبحث والفرز' },
  storage: { label: 'التخزين والرفع', icon: 'cloud_upload', description: 'السعة وحدود رفع الملفات' },
  'folder-import': { label: 'استيراد المجلدات', icon: 'folder_copy', description: 'مراجعة واستيراد الوسائط من مجلدات الخادم المعتمدة' },
  backups: { label: 'النسخ الاحتياطي', icon: 'cloud_upload', description: 'حماية قاعدة البيانات والملفات' },
  recycle: { label: 'سلة المحذوفات', icon: 'delete', description: 'استعادة العناصر المحذوفة' },
  audit: { label: 'سجل النشاطات', icon: 'description', description: 'مراجعة العمليات المسجلة' },
  health: { label: 'حالة النظام', icon: 'monitor_heart', description: 'جاهزية الخدمات الأساسية' },
}

export const adminGroups = [
  ['المستخدمون والصلاحيات', ['users', 'permissions']],
  ['التصنيفات والوسوم', ['categories', 'tags']],
  ['العمليات والنظام', ['storage', 'folder-import', 'backups', 'recycle', 'audit', 'health']],
]

export function adminDestination(section) {
  if (section === 'health') return { name: 'foundation' }
  if (section === 'users') return { name: 'users' }
  return { name: 'security', query: section === 'overview' ? {} : { tab: section } }
}

export const adminDate = value => value ? new Date(value).toLocaleString('ar-EG', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Cairo',
}) : '—'
export const adminBytes = value => {
  if (!Number.isFinite(value)) return '—'
  const unit = Math.max(0, [1, 1024, 1024 ** 2, 1024 ** 3, 1024 ** 4].findLastIndex(size => value >= size))
  return `${(value / 1024 ** unit).toLocaleString('ar-EG', { maximumFractionDigits: 2 })} ${['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت', 'تيرابايت'][unit]}`
}

export const resourceLabels = {
  'assets.asset': 'أصل إعلامي', 'assets.category': 'تصنيف', 'assets.tag': 'وسم',
  'projects.project': 'مشروع', 'projects.occurrence': 'مجلد', 'projects.projectversion': 'نسخة مشروع',
  'projects.assignment': 'تكليف', 'projects.visitor': 'زائر', 'projects.recurringschedule': 'جدول تكرار',
}

export function adminError(error) {
  const status = error.response?.status
  if (status === 400) return 'تعذر تنفيذ الإجراء. راجع القيم المدخلة وإعدادات الخادم.'
  if (status === 403) return 'ليس لديك صلاحية لتنفيذ هذا الإجراء.'
  if (status === 404) return 'العنصر غير متاح.'
  if (status === 409) return 'تغيّرت البيانات. حدّث العرض وأعد المحاولة.'
  if (status === 503) return 'الخدمة أو طابور المهام غير متاح حاليًا.'
  return 'تعذر الاتصال بالخادم. أعد المحاولة.'
}
