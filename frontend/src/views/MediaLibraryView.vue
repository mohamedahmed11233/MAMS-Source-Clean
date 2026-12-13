<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useLibraryStore } from '../stores/library'
import { useAuthStore } from '../stores/auth'
import LibraryLookup from '../components/LibraryLookup.vue'
import LibraryAssetCard from '../components/LibraryAssetCard.vue'
import AppIcon from '../components/AppIcon.vue'
import '../library.css'
import '../search.css'

const route = useRoute(), router = useRouter(), library = useLibraryStore(), auth = useAuthStore()
const advanced = ref(false), view = ref('grid'), validation = ref(''), dates = ref(null)
const searchInput = ref(null), picked = reactive({})
const searchMode = computed(() => route.path === '/search' || Boolean(route.query.q))
// Preserve existing text-filter deep links as well as the ID-based controls.
const defaults = { q: '', filename: '', tag: '', category: '', tag_id: '', category_id: '', media_type: '', project: '', project_type: '', uploader: '', uploaded_by: '', date_field: 'created_at', date_from: '', date_to: '', ordering: 'newest', page_size: '8' }
const filters = reactive({ ...defaults })
const canUpload = computed(() => ['editor', 'administrator'].includes(auth.user?.role))
const requested = () => ({ page_size: 8, ...route.query })
const pageSize = computed(() => Math.max(1, Math.min(100, Number(route.query.page_size) || 8)))
const page = computed(() => route.query.page === 'last' ? Math.max(1, Math.ceil(library.count / pageSize.value)) : Math.max(1, Number(route.query.page) || 1))
const range = computed(() => `${((page.value - 1) * pageSize.value + 1).toLocaleString('ar-EG')}–${Math.min(page.value * pageSize.value, library.count).toLocaleString('ar-EG')}`)
const filterKeys = ['q', 'filename', 'tag', 'category', 'tag_id', 'category_id', 'media_type', 'project', 'project_type', 'uploader', 'uploaded_by', 'date_from', 'date_to']
const filtered = computed(() => filterKeys.some(key => Boolean(route.query[key])))
const extraFilters = computed(() => ['filename', 'tag', 'category', 'tag_id', 'project_type', 'uploader', 'uploaded_by'].filter(key => Boolean(route.query[key])).length)
const textLinks = computed(() => ['q', 'tag', 'category', 'uploader'].filter(key => route.query[key]).map(key => ({ key, label: { q: 'البحث', tag: 'نص الوسم', category: 'نص التصنيف', uploader: 'اسم الرافع' }[key], value: String(route.query[key]) })))
const hasDate = computed(() => Boolean(route.query.date_from || route.query.date_to))
const dateCaption = computed(() => hasDate.value ? `${{ created_at: 'تاريخ التسجيل', uploaded_at: 'تاريخ الرفع', capture_date: 'تاريخ الالتقاط' }[filters.date_field] || 'التاريخ'} محدد` : 'كل التواريخ')
const countLabel = computed(() => library.count === 1 ? 'مادة واحدة' : library.count === 2 ? 'مادتان' : `${library.count.toLocaleString('ar-EG')} ${library.count === 0 || library.count % 100 >= 3 && library.count % 100 <= 10 ? 'مواد' : 'مادة'}`)
const totalPages = computed(() => Math.max(1, Math.ceil(library.count / pageSize.value)))
const visiblePages = computed(() => { const start = Math.max(1, Math.min(page.value - 2, totalPages.value - 4)); return Array.from({ length: Math.min(5, totalPages.value) }, (_, index) => start + index) })
const searchChips = computed(() => {
  const labels = { media_type: 'نوع الملف', project: 'المشروع', category_id: 'التصنيف', tag_id: 'الوسم', uploaded_by: 'رافع الملف', filename: 'اسم الملف', project_type: 'نوع المشروع', tag: 'نص الوسم', category: 'نص التصنيف', uploader: 'اسم الرافع' }
  const media = { image: 'صور', video: 'فيديو', audio: 'صوت', project_file: 'ملفات مشاريع' }
  const types = { recurring_occasion: 'مشروع متكرر', ongoing: 'مستمر', one_time: 'مرة واحدة' }
  const lookup = { project: 'project', category_id: 'category', tag_id: 'tag', uploaded_by: 'uploader' }
  const chips = Object.entries(labels).filter(([key]) => route.query[key]).map(([key, label]) => {
    const value = String(route.query[key])
    return { key, keys: [key], label, value: key === 'media_type' ? media[value] || value : key === 'project_type' ? types[value] || value : lookup[key] ? picked[`${lookup[key]}:${value}`] || `رقم ${value}` : value }
  })
  if (route.query.date_from || route.query.date_to) chips.push({ key: 'dates', keys: ['date_from', 'date_to', 'date_field'], label: { created_at: 'تاريخ التسجيل', uploaded_at: 'تاريخ الرفع', capture_date: 'تاريخ الالتقاط' }[String(route.query.date_field || 'created_at')], value: `${route.query.date_from || 'أي بداية'} — ${route.query.date_to || 'أي نهاية'}` })
  return chips
})
function remember(kind, record) { picked[`${kind}:${record.id}`] = record.name || record.username }
async function submitSearch(applyDraft = true) {
  if (applyDraft && filters.date_from && filters.date_to && filters.date_from > filters.date_to) { validation.value = 'تاريخ النهاية يجب أن يساوي تاريخ البداية أو يليه.'; return }
  validation.value = ''
  const query = { ...route.query }; delete query.page
  if (applyDraft) for (const key of Object.keys(defaults).filter(key => key !== 'q')) {
    const committed = typeof route.query[key] === 'string' ? route.query[key] : defaults[key]
    if (filters[key] !== committed) { if (filters[key] !== '') query[key] = filters[key]; else delete query[key] }
  }
  const text = filters.q.trim()
  if (text) query.q = text
  else { delete query.q; if (query.ordering === 'relevance') delete query.ordering }
  const before = route.fullPath; await router.push({ path: route.path, query })
  if (before === route.fullPath) await library.load(requested())
}
async function clearSearch() { filters.q = ''; await submitSearch(false); searchInput.value?.focus() }
function clearSearchFilter(keys) { const query = { ...route.query }; for (const key of keys) delete query[key]; delete query.page; router.push({ path: route.path, query }) }
function resetFilters() { clearSearchFilter([...filterKeys.filter(key => key !== 'q'), 'date_field']) }

watch(() => route.query, () => {
  for (const key of Object.keys(defaults)) filters[key] = typeof route.query[key] === 'string' ? route.query[key] : defaults[key]
  if (filters.ordering === 'relevance' && !filters.q) filters.ordering = 'newest'
  validation.value = ''
  library.load(requested())
}, { immediate: true })

async function apply() {
  if (filters.date_from && filters.date_to && filters.date_from > filters.date_to) {
    validation.value = 'تاريخ النهاية يجب أن يساوي تاريخ البداية أو يليه.'
    return
  }
  validation.value = ''
  const query = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== ''))
  const before = route.fullPath
  await router.push({ path: route.path, query })
  if (before === route.fullPath) await library.load(requested())
  if (dates.value) dates.value.open = false
}
async function reset() {
  Object.assign(filters, defaults); validation.value = ''
  const before = route.fullPath
  await router.push({ path: route.path, query: {} })
  if (before === route.fullPath) await library.load(requested())
  if (dates.value) dates.value.open = false
}
function clearText(key) {
  const query = { ...route.query }; delete query[key]; delete query.page
  router.push({ path: route.path, query })
}
function turn(number) {
  router.push({ path: route.path, query: { ...route.query, page: String(number) } })
}
onBeforeUnmount(() => library.clear())
</script>

<template>
  <section class="library-pilot" :class="{ 'search-results': searchMode }" dir="rtl" lang="ar" :aria-label="searchMode ? 'نتائج البحث' : 'مكتبة الوسائط'">
    <nav v-if="searchMode" class="search-breadcrumb" aria-label="مسار التنقل"><RouterLink to="/library">المكتبة</RouterLink><span aria-hidden="true">‹</span><span>نتائج البحث</span><template v-if="route.query.q"><span aria-hidden="true">‹</span><strong dir="auto">«{{ route.query.q }}»</strong></template></nav>
    <div v-if="!searchMode" class="library-heading">
      <div><h1>مكتبة الوسائط</h1><span class="library-count" aria-live="polite">{{ library.loading ? 'جارٍ التحميل…' : library.error ? 'العدد غير متاح' : countLabel }}</span></div>
      <RouterLink v-if="canUpload" class="mams-button mams-button-primary" to="/upload"><AppIcon name="cloud_upload" />رفع ملفات</RouterLink>
    </div>

    <div :class="{ 'search-panel': searchMode }">
    <template v-if="searchMode">
      <form class="search-main" role="search" @submit.prevent="submitSearch"><AppIcon name="search" /><input ref="searchInput" v-model="filters.q" type="search" aria-label="بحث في الوسائط" maxlength="200" placeholder="ابحث باسم الملف أو الملاحظات أو الوسوم أو التصنيفات أو الرافع…" /><button v-if="filters.q" type="button" class="search-clear-query" aria-label="مسح نص البحث" @click="clearSearch"><span aria-hidden="true">×</span></button><button class="mams-button mams-button-primary" type="submit"><AppIcon name="search" />بحث</button></form>
      <div class="search-heading"><h1>نتائج البحث<template v-if="route.query.q"> عن: <span dir="auto">«{{ route.query.q }}»</span></template></h1><span class="library-count" aria-live="polite">{{ library.loading ? 'جارٍ التحميل…' : library.error ? 'العدد غير متاح' : countLabel }}</span></div>
    </template>
    <form class="library-filters" aria-label="فلاتر المكتبة" @submit.prevent="apply">
      <div class="library-filter-row">
        <label class="library-type"><span class="mams-sr-only">نوع الملف</span><select v-model="filters.media_type" class="library-control" @change="apply"><option value="">كل أنواع الملفات</option><option value="image">صور</option><option value="video">فيديو</option><option value="audio">صوت</option><option value="project_file">ملفات مشاريع</option></select></label>
        <LibraryLookup @selected="record => remember('project', record)" v-model="filters.project" compact kind="project" label="المشروع" placeholder="كل المشاريع" @update:modelValue="apply" />
        <LibraryLookup @selected="record => remember('category', record)" v-model="filters.category_id" compact kind="category" label="التصنيف" placeholder="كل التصنيفات" @update:modelValue="apply" />
        <details ref="dates" class="library-date" @keydown.esc="dates.open = false">
          <summary class="library-control" :class="{ 'has-value': hasDate }"><AppIcon name="calendar_today" />{{ dateCaption }}<span class="library-chevron" /></summary>
          <div class="library-date-panel">
            <label>نوع التاريخ<select v-model="filters.date_field" class="library-control"><option value="created_at">تاريخ التسجيل</option><option value="uploaded_at">تاريخ الرفع</option><option value="capture_date">تاريخ الالتقاط</option></select></label>
            <div class="library-date-bounds"><label>من تاريخ<input v-model="filters.date_from" class="library-control" type="date" /></label><label>إلى تاريخ<input v-model="filters.date_to" class="library-control" type="date" /></label></div>
            <p class="library-date-hint">الحدود شاملة لليوم حسب توقيت الخادم.</p>
            <div class="library-panel-actions"><button class="mams-button mams-button-primary" type="submit">تطبيق التاريخ</button><button class="mams-button" type="button" @click="filters.date_from = ''; filters.date_to = ''; filters.date_field = 'created_at'; apply()">مسح التاريخ</button></div>
          </div>
        </details>
        <button class="library-advanced-toggle" type="button" :aria-expanded="advanced" aria-controls="library-advanced" @click="advanced = !advanced"><AppIcon name="settings" />فلاتر متقدمة<span v-if="extraFilters">{{ extraFilters.toLocaleString('ar-EG') }}</span></button>
      </div>
      <div v-if="advanced" id="library-advanced" class="library-advanced">
        <label>اسم الملف<input v-model="filters.filename" maxlength="255" class="library-control" /></label>
        <LibraryLookup @selected="record => remember('tag', record)" v-model="filters.tag_id" compact kind="tag" label="الوسم" placeholder="كل الوسوم" />
        <LibraryLookup @selected="record => remember('uploader', record)" v-model="filters.uploaded_by" compact kind="uploader" label="رافع الملف" placeholder="كل المستخدمين المتاحين" />
        <label>نوع المشروع<select v-model="filters.project_type" class="library-control"><option value="">كل أنواع المشاريع</option><option value="recurring_occasion">مشروع متكرر</option><option value="ongoing">مستمر</option><option value="one_time">مرة واحدة</option></select></label>
        <div class="library-panel-actions"><button class="mams-button mams-button-primary" type="submit">تطبيق الفلاتر</button><button class="mams-button" type="button" @click="reset">مسح البحث والفلاتر</button></div>
      </div>
      <div v-if="searchMode && searchChips.length" class="library-applied search-applied"><span class="search-applied-label">الفلاتر المطبقة:</span><span v-for="item in searchChips" :key="item.key" class="library-query-chip"><span dir="auto">{{ item.label }}: {{ item.value }}</span><button type="button" :aria-label="`مسح ${item.label}`" @click="clearSearchFilter(item.keys)"><span aria-hidden="true">×</span></button></span><button type="button" class="library-clear" @click="resetFilters">إعادة تعيين الفلاتر</button></div>
      <div v-else-if="filtered && !searchMode" class="library-applied"><span v-for="item in textLinks" :key="item.key" class="library-query-chip"><span dir="auto">{{ item.label }}: {{ item.value }}</span><button type="button" :aria-label="`مسح ${item.label}`" @click="clearText(item.key)"><AppIcon name="close" /></button></span><button class="library-clear" type="button" @click="reset">مسح البحث والفلاتر</button></div>
      <p v-if="validation" class="library-validation" role="alert">{{ validation }}</p>
    </form>
    </div>

    <div class="library-toolbar">
      <p v-if="searchMode" class="search-results-summary" aria-live="polite">{{ library.loading ? 'جارٍ تحميل النتائج…' : library.error ? 'تعذر عرض النتائج' : library.count ? `عرض ${range} من ${library.count.toLocaleString('ar-EG')} مواد` : '٠ مواد' }}</p>
      <label>ترتيب حسب<select v-model="filters.ordering" class="library-sort" @change="apply"><option value="newest">الأحدث إضافةً</option><option value="oldest">الأقدم إضافةً</option><option value="filename">اسم الملف</option><option v-if="route.query.q" value="relevance">الأكثر صلة</option></select></label>
      <div class="library-view-toggle" role="group" aria-label="طريقة العرض"><button type="button" :aria-pressed="view === 'grid'" aria-label="شبكة" @click="view = 'grid'"><AppIcon name="grid_view" /></button><button type="button" :aria-pressed="view === 'list'" aria-label="قائمة" @click="view = 'list'"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5h14M8 12h14M8 19h14M2 5h1M2 12h1M2 19h1" /></svg></button></div>
      <label v-if="searchMode" class="library-page-size"><span>في الصفحة</span><select v-model="filters.page_size" class="library-sort" aria-label="عدد المواد في الصفحة" @change="apply"><option value="8">٨</option><option value="16">١٦</option><option v-if="!['8', '16'].includes(filters.page_size)" :value="filters.page_size">{{ filters.page_size }}</option></select></label>
    </div>

    <div v-if="library.error" class="library-empty library-api-error" role="alert"><AppIcon name="error" /><h2>تعذر تحميل المواد</h2><p>{{ library.error }}</p><button class="mams-button" @click="library.load(requested())"><AppIcon name="refresh" />إعادة المحاولة</button></div>
    <div v-else-if="library.loading" class="library-loading" role="status" aria-label="جارٍ تحميل المواد" aria-busy="true"><span class="mams-sr-only">جارٍ تحميل المواد…</span><div class="library-results" :class="{ 'is-list': view === 'list' }"><div v-for="n in 8" :key="n" class="library-skeleton" aria-hidden="true"><div /><span /><span /></div></div></div>
    <div v-else-if="!library.assets.length" class="library-empty"><span class="library-empty-icon"><AppIcon :name="filtered ? 'search' : 'video_library'" /></span><h2>{{ filtered ? 'لا توجد نتائج مطابقة' : 'لا توجد مواد في المكتبة بعد' }}</h2><p>{{ filtered ? 'جرّب عبارة أخرى أو خفف الفلاتر.' : 'ارفع صورك وفيديوهاتك لتبدأ تصفّحها والبحث عنها هنا.' }}</p><button v-if="filtered" class="mams-button" @click="reset">مسح البحث والفلاتر</button><RouterLink v-else-if="canUpload" class="mams-button mams-button-primary" to="/upload"><AppIcon name="cloud_upload" />رفع ملفات</RouterLink></div>
    <ul v-else class="library-results" :class="{ 'is-list': view === 'list' }" aria-label="الأصول الإعلامية"><LibraryAssetCard v-for="asset in library.assets" :key="asset.id" :asset="asset" :query="String(route.query.q || '')" :list="view === 'list'" :rich="searchMode" /></ul>

    <footer class="library-pagination">
      <p aria-live="polite">{{ library.loading ? 'جارٍ تحميل المواد…' : library.error ? 'تعذر عرض النتائج' : library.count ? `عرض ${range} من ${library.count.toLocaleString('ar-EG')} مواد` : '٠ مواد' }}</p>
      <nav aria-label="صفحات المكتبة"><button :disabled="library.loading || Boolean(library.error) || !library.previous" aria-label="الصفحة السابقة" @click="turn(page - 1)"><span class="library-page-arrow" /></button><template v-if="searchMode && !library.loading && !library.error && library.count"><button v-for="item in visiblePages" :key="item" type="button" :class="{ 'library-current-page': item === page }" :aria-current="item === page ? 'page' : undefined" :aria-label="`الصفحة ${item}`" @click="turn(item)">{{ item.toLocaleString('ar-EG') }}</button></template><span v-else-if="!library.loading && !library.error && library.count" class="library-current-page" aria-current="page">{{ page.toLocaleString('ar-EG') }}</span><button :disabled="library.loading || Boolean(library.error) || !library.next" aria-label="الصفحة التالية" @click="turn(page + 1)"><span class="library-page-arrow is-next" /></button></nav>
      <label v-if="!searchMode" class="library-page-size"><span class="mams-sr-only">عدد المواد في الصفحة</span><select v-model="filters.page_size" class="library-sort" @change="apply"><option value="8">٨ مواد في الصفحة</option><option value="16">١٦ مادة في الصفحة</option><option v-if="!['8', '16'].includes(filters.page_size)" :value="filters.page_size">{{ Number(filters.page_size).toLocaleString('ar-EG') }} مادة في الصفحة</option></select></label>
    </footer>
  </section>
</template>
