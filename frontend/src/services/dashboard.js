export const dashboardDefaults = {
  welcome_text: 'مرحبًا،', recent_title: 'أحدث المواد المضافة', quick_title: 'الوصول السريع',
  quick_subtitle: 'اختصارات النظام', projects_title: 'مشاريع قيد العمل',
  show_recent: true, show_shortcuts: true, show_projects: true, project_mode: 'automatic', projects: [],
  entrance_mode: 'automatic', entrance_assets: [],
  shortcuts: [
    { to: '/library', title: 'مكتبة الوسائط', subtitle: 'تصفّح الأصول وابحث في المواد المتاحة', image_asset: null },
    { to: '/workflows', title: 'المشاريع والإنتاج', subtitle: 'الإصدارات والمراجعة والتسليم', image_asset: null },
    { to: '/calendar', title: 'تقويم العمل', subtitle: 'المجلدات ومواعيد المشروعات', image_asset: null },
  ],
}
export const shortcutDestinations = {
  '/library': 'المكتبة', '/workflows': 'المشاريع', '/calendar': 'التقويم', '/upload': 'رفع الملفات',
  '/deliveries': 'التسليمات', '/profile': 'حسابي', '/security': 'الإعدادات', '/users': 'المستخدمون',
}
