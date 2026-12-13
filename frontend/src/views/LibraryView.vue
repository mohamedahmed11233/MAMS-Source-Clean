<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLibraryStore } from '../stores/library'
import { useAuthStore } from '../stores/auth'
import AssetResults from '../components/AssetResults.vue'
import LibraryLookup from '../components/LibraryLookup.vue'
const route = useRoute(), router = useRouter(), library = useLibraryStore(), auth = useAuthStore()
const view = ref('grid'), advanced = ref(false)
const defaults = { q: '', filename: '', tag: '', category: '', tag_id: '', category_id: '', media_type: '', project: '', project_type: '', uploader: '', uploaded_by: '', date_field: 'created_at', date_from: '', date_to: '', ordering: 'newest', page_size: '24' }
const filters = reactive({ ...defaults })
const projectRoute = computed(() => route.params.projectId || '')
const page = computed(() => Number(route.query.page || 1))
const params = () => ({ ...route.query, ...(projectRoute.value ? { project: projectRoute.value } : {}) })
watch(() => [route.query, route.params.projectId], () => {
  Object.keys(defaults).forEach(key => { filters[key] = typeof route.query[key] === 'string' ? route.query[key] : defaults[key] })
  if (projectRoute.value) filters.project = String(projectRoute.value)
  library.load({ page_size: 24, ...params() })
}, { immediate: true })
async function search() {
  const query = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== ''))
  const before = route.fullPath
  await router.push({ path: route.path, query })
  // A repeated submission of the same URL is also a retry.
  if (before === route.fullPath) await library.load({ page_size: 24, ...params() })
}
function turn(number) { router.push({ path: route.path, query: { ...route.query, page: String(number) } }) }
function reset() { Object.assign(filters, defaults); router.push({ path: route.path, query: {} }) }
onBeforeUnmount(() => library.clear())
</script>
<template>
  <section>
    <div class="mb-7 flex flex-wrap items-end justify-between gap-4"><div><p class="text-sm text-cyan-300">المكتبة الإعلامية</p><h1 class="mt-2 text-3xl font-bold">{{ projectRoute ? 'أصول المشروع' : 'ابحث عن الأصل المناسب' }}</h1><p class="mt-3 text-slate-400">صور وفيديو وصوت وملفات إنتاج، ضمن صلاحيات حسابك.</p></div><RouterLink v-if="['editor', 'administrator'].includes(auth.user?.role)" class="primary" to="/upload">رفع ملفات</RouterLink></div>
    <form class="panel mb-7 space-y-4" aria-label="بحث المكتبة" @submit.prevent="search">
      <div class="flex flex-wrap gap-3"><label class="min-w-48 flex-1"><span class="mb-1 block text-sm">بحث شامل</span><input v-model="filters.q" class="field" type="search" maxlength="200" placeholder="اسم الملف، ملاحظات، وسم، تصنيف أو رافع الملف" /></label><label><span class="mb-1 block text-sm">نوع الوسائط</span><select v-model="filters.media_type" class="field"><option value="">الكل</option><option value="image">صور</option><option value="video">فيديو</option><option value="audio">صوت</option><option value="project_file">ملفات إنتاج</option></select></label><button class="primary self-end" type="submit">بحث</button><button class="secondary self-end" type="button" :aria-expanded="advanced" @click="advanced = !advanced">مرشحات متقدمة</button></div>
      <div v-show="advanced" class="grid gap-4 border-t border-slate-700 pt-4 sm:grid-cols-2 lg:grid-cols-3">
        <label>اسم الملف<input v-model="filters.filename" class="field mt-1" maxlength="255" /></label>
        <label>نص الوسم<input v-model="filters.tag" class="field mt-1" maxlength="100" /></label><label>نص التصنيف<input v-model="filters.category" class="field mt-1" maxlength="100" /></label>
        <LibraryLookup v-model="filters.tag_id" kind="tag" label="وسم محدد" /><LibraryLookup v-model="filters.category_id" kind="category" label="تصنيف محدد" />
        <LibraryLookup v-if="!projectRoute" v-model="filters.project" kind="project" label="المشروع" />
        <label>نوع المشروع<select v-model="filters.project_type" class="field mt-1"><option value="">الكل</option><option value="recurring_occasion">مشروع متكرر</option><option value="ongoing">مستمر</option><option value="one_time">مرة واحدة</option></select></label>
        <LibraryLookup v-model="filters.uploaded_by" kind="uploader" label="رافع الملف" />
        <label>حقل التاريخ<select v-model="filters.date_field" class="field mt-1"><option value="created_at">تاريخ التسجيل</option><option value="uploaded_at">تاريخ الرفع</option><option value="capture_date">تاريخ الالتقاط</option></select></label>
        <label>من تاريخ<input v-model="filters.date_from" type="date" class="field mt-1" /></label><label>إلى تاريخ<input v-model="filters.date_to" type="date" class="field mt-1" /></label>
      </div>
      <div class="flex flex-wrap items-center gap-3"><label>الترتيب<select v-model="filters.ordering" class="field ms-2 inline-block w-auto"><option value="newest">الأحدث</option><option value="oldest">الأقدم</option><option value="filename">اسم الملف</option><option value="relevance">الأكثر صلة</option></select></label><label>لكل صفحة<select v-model="filters.page_size" class="field ms-2 inline-block w-auto"><option value="24">24</option><option value="50">50</option><option value="100">100</option></select></label><button type="button" class="secondary" @click="reset">مسح المرشحات</button></div>
    </form>
    <div class="mb-4 flex items-center justify-between gap-3"><p aria-live="polite">{{ library.loading ? 'جارٍ البحث…' : `${library.count.toLocaleString('ar')} أصل` }}</p><div class="flex gap-2" role="group" aria-label="طريقة العرض"><button class="secondary" :aria-pressed="view === 'grid'" @click="view = 'grid'">شبكة</button><button class="secondary" :aria-pressed="view === 'list'" @click="view = 'list'">قائمة</button></div></div>
    <p v-if="library.error" class="notice" role="alert">{{ library.error }} <button class="underline" @click="library.load({ page_size: 24, ...params() })">إعادة المحاولة</button></p>
    <p v-else-if="library.loading" class="panel" role="status">جارٍ تحميل الأصول…</p>
    <div v-else-if="!library.assets.length" class="panel py-12 text-center"><h2 class="text-xl">لا توجد أصول مطابقة</h2><p class="mt-2 text-slate-400">جرّب عبارة أخرى أو خفف المرشحات.</p></div>
    <AssetResults v-else :assets="library.assets" :view="view" :query="String(route.query.q || '')" />
    <nav v-if="library.count && !library.loading" class="mt-6 flex items-center justify-center gap-5" aria-label="صفحات المكتبة"><button class="secondary" :disabled="!library.previous" @click="turn(page - 1)">الصفحة السابقة</button><span>صفحة {{ page.toLocaleString('ar') }}</span><button class="secondary" :disabled="!library.next" @click="turn(page + 1)">الصفحة التالية</button></nav>
  </section>
</template>
