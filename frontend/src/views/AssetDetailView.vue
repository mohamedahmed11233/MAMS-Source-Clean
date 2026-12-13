<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useAssetDetails } from '../composables/useAssetDetails'
import { useAuthStore } from '../stores/auth'
import LibraryAssetCard from '../components/LibraryAssetCard.vue'
import AssetMetadataEditor from '../components/AssetMetadataEditor.vue'
import AppIcon from '../components/AppIcon.vue'
import '../library.css'
import '../asset-details.css'

const { asset, loading, error, previewError, related, relatedPage, relatedNext, relatedCount, relatedBusy, relatedError, tab, editing, confirmRecycle, recycling, recycleError, actionBusy, actionError, notice, refreshError, canEdit, fileAttached, canProcess, load, refreshDetails, loadRelated, recycle, mediaAction, saved, retryPreview } = useAssetDetails()
const auth = useAuthStore()
const sourcePaths = computed(() => auth.user?.role === 'administrator' ? asset.value?.source_paths ?? [] : [])
const editButton = ref(null), expandedNotes = ref(false)
const types = { image: 'صورة', video: 'فيديو', audio: 'صوت', project_file: 'ملف إنتاج' }
const icons = { image: 'photo_camera', video: 'play_arrow', audio: 'graphic_eq', project_file: 'description' }
const processing = { no_file: 'لم يُرفق ملف', pending: 'بانتظار المعالجة', processing: 'جارٍ المعالجة', ready: 'جاهز', failed: 'تعذّرت المعالجة', queue_failed: 'تعذّرت جدولة المعالجة' }
const integrity = { unknown: 'لم يتم التحقق', valid: 'سليم', invalid: 'لم يجتز فحص السلامة' }
const projectTypes = { recurring_occasion: 'مشروع متكرر', ongoing: 'مستمر', one_time: 'مرة واحدة' }
const date = value => value ? new Date(value).toLocaleString('ar-EG') : 'غير مسجل'
const shortDate = value => value ? new Date(value).toLocaleDateString('ar-EG') : 'غير مسجل'
const extension = computed(() => asset.value?.original_filename.includes('.') ? asset.value.original_filename.split('.').at(-1).toUpperCase() : '')
const size = computed(() => {
  const value = asset.value?.size_bytes
  if (value == null) return 'غير متاح'
  const unit = value >= 1024 ** 3 ? 3 : value >= 1024 ** 2 ? 2 : value >= 1024 ? 1 : 0
  return `${(value / 1024 ** unit).toLocaleString('ar-EG', { maximumFractionDigits: 2 })} ${['بايت', 'كيلوبايت', 'ميجابايت', 'جيجابايت'][unit]}`
})
const duration = computed(() => {
  if (asset.value?.duration_seconds == null) return 'غير متاحة'
  const seconds = Math.floor(Number(asset.value.duration_seconds))
  return `${Math.floor(seconds / 60).toString().padStart(2, '0')}:${(seconds % 60).toString().padStart(2, '0')}`
})
const unavailable = computed(() => asset.value?.integrity_status === 'invalid' ? 'المعاينة غير متاحة: يلزم التحقق من سلامة الملف.' : ['pending', 'processing', 'failed', 'queue_failed', 'no_file'].includes(asset.value?.processing_status) ? processing[asset.value.processing_status] : 'لا تتوفر معاينة لهذا الأصل حاليًا.')
const projectName = id => asset.value?.projects?.find(item => item.id === id)?.name || `مشروع #${id}`
const workflowLink = (project, occurrence) => ({ path: `/projects/${project}/workflow`, query: occurrence ? { occurrence: String(occurrence) } : {} })
function tabKey(event) {
  const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')], index = tabs.indexOf(document.activeElement)
  const target = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : event.key === 'ArrowLeft' ? (index + 1) % tabs.length : event.key === 'ArrowRight' ? (index + tabs.length - 1) % tabs.length : null
  if (target !== null) { event.preventDefault(); tabs[target].focus(); tabs[target].click() }
}
watch(editing, async value => { if (!value) { await nextTick(); editButton.value?.focus() } })
watch(() => asset.value?.id, () => { expandedNotes.value = false })
</script>

<template>
  <section class="asset-details" dir="rtl" lang="ar">
    <nav class="asset-breadcrumb" aria-label="مسار التنقل"><RouterLink to="/library">العودة إلى المكتبة</RouterLink><span aria-hidden="true">/</span><span v-if="asset" dir="auto">{{ asset.original_filename }}</span></nav>
    <div v-if="loading" class="asset-loading" role="status">جارٍ تحميل التفاصيل…<div /></div>
    <div v-else-if="error" class="asset-load-error" role="alert"><AppIcon name="error" /><p>{{ error }}</p><button class="mams-button" @click="load">إعادة المحاولة</button></div>
    <template v-else-if="asset">
      <div class="asset-detail-heading">
        <div class="asset-detail-title"><h1 dir="auto">{{ asset.original_filename }}</h1><span class="asset-type-badge"><AppIcon :name="icons[asset.media_type] || 'description'" />{{ types[asset.media_type] || 'ملف' }}</span><span v-if="asset.is_sensitive" class="asset-sensitive-badge"><AppIcon name="lock" />حساس</span></div>
        <div class="asset-heading-actions"><a v-if="asset.download_url" :href="asset.download_url" class="mams-button mams-button-primary">تنزيل الأصل</a><button v-if="canEdit" ref="editButton" class="mams-button" @click="editing = true">تعديل</button><button v-if="canEdit" class="asset-recycle-button" @click="confirmRecycle = !confirmRecycle">نقل إلى سلة المحذوفات</button></div>
      </div>
      <div v-if="confirmRecycle" class="asset-recycle-confirm"><p>سيختفي الأصل من المكتبة مع الاحتفاظ به 30 يومًا على الأقل.</p><button class="mams-button" :disabled="recycling" @click="recycle">تأكيد النقل للسلة</button><button class="mams-button" :disabled="recycling" @click="confirmRecycle = false">إلغاء</button></div>
      <p v-if="recycleError" class="asset-inline-error" role="alert">{{ recycleError }}</p>
      <p v-if="notice" class="asset-notice" role="status">{{ notice }}</p>
      <p v-if="refreshError" class="asset-inline-error" role="alert">{{ refreshError }} <button @click="refreshDetails">تحديث البيانات</button></p>
      <div class="asset-overview">
        <div class="asset-preview" aria-label="معاينة الملف">
          <div v-if="previewError" class="asset-preview-unavailable" role="alert"><AppIcon name="error" /><p>تعذر تحميل المعاينة. أعد تحميل التفاصيل للمحاولة مجددًا.</p><button class="mams-button" @click="retryPreview">إعادة المحاولة</button></div>
          <img v-else-if="asset.preview_url && asset.media_type === 'image'" :src="asset.preview_url" :alt="asset.original_filename" @error="previewError = true" />
          <video v-else-if="asset.preview_url && asset.media_type === 'video'" :key="asset.id" :src="asset.preview_url" :poster="asset.thumbnail_url || undefined" controls preload="metadata" :aria-label="asset.original_filename" @error="previewError = true" />
          <div v-else class="asset-preview-unavailable"><AppIcon :name="icons[asset.media_type] || 'description'" /><p>{{ unavailable }}</p><button class="mams-button" @click="refreshDetails">تحديث الحالة</button></div>
        </div>
        <aside class="asset-sidebar" aria-label="بيانات الأصل">
          <section class="asset-info-card"><div class="asset-card-heading"><h2>معلومات الملف</h2><span>رقم {{ asset.id }}</span></div><dl class="asset-facts">
            <div><dt>النوع</dt><dd class="asset-kind-value"><span>{{ types[asset.media_type] }}</span><bdi v-if="extension" dir="ltr">{{ extension }}</bdi></dd></div><div><dt>الحجم</dt><dd>{{ size }}</dd></div>
            <div><dt>الأبعاد</dt><dd dir="ltr">{{ asset.width && asset.height ? `${asset.width} × ${asset.height}` : 'غير متاحة' }}</dd></div><div><dt>المدة</dt><dd :dir="asset.duration_seconds != null ? 'ltr' : undefined">{{ duration }}</dd></div>
            <div><dt>تاريخ الالتقاط</dt><dd :title="date(asset.capture_date)">{{ shortDate(asset.capture_date) }}</dd></div><div><dt>تاريخ الرفع</dt><dd :title="date(asset.uploaded_at)">{{ shortDate(asset.uploaded_at) }}</dd></div><div class="asset-fact-full"><dt>تم الرفع بواسطة</dt><dd dir="auto">{{ asset.uploader?.username || 'غير متاح' }}</dd></div>
            <div v-if="sourcePaths.length" class="asset-fact-full">
              <dt>مصدر الملف</dt>
              <dd v-for="source in sourcePaths" :key="JSON.stringify([source.root_alias, source.relative_path])">
                <bdi>{{ source.root_alias }}</bdi> · <bdi class="break-all">{{ source.relative_path }}</bdi>
              </dd>
            </div>
          </dl></section>
          <section class="asset-info-card asset-description"><h2>الملاحظات والتصنيف</h2><p class="asset-notes" :class="{ expanded: expandedNotes }" dir="auto">{{ asset.notes || 'لا توجد ملاحظات.' }}</p><button v-if="asset.notes && asset.notes.length > 160" class="asset-text-action" @click="expandedNotes = !expandedNotes">{{ expandedNotes ? 'عرض أقل' : 'عرض الملاحظات كاملة' }}</button><h3>التصنيفات</h3><div class="asset-taxonomy"><RouterLink v-for="category in asset.category_labels || []" :key="category.id" :to="{ path: '/library', query: { category_id: category.id } }">{{ category.name }}</RouterLink><span v-if="!asset.category_labels?.length" class="asset-muted">لا توجد تصنيفات.</span></div><h3>الوسوم</h3><div class="asset-taxonomy"><RouterLink v-for="tag in asset.tag_labels || []" :key="tag.id" :to="{ path: '/library', query: { tag_id: tag.id } }">{{ tag.name }}</RouterLink><span v-if="!asset.tag_labels?.length" class="asset-muted">لا توجد وسوم.</span></div></section>
        </aside>
      </div>
      <section class="asset-context">
        <div class="asset-tabs" role="tablist" aria-label="تفاصيل الملف" @keydown="tabKey">
          <button id="asset-tab-links" role="tab" :aria-selected="tab === 'links'" :tabindex="tab === 'links' ? 0 : -1" aria-controls="asset-panel-links" @click="tab = 'links'">الارتباطات</button>
          <button id="asset-tab-related" role="tab" :aria-selected="tab === 'related'" :tabindex="tab === 'related' ? 0 : -1" aria-controls="asset-panel-related" @click="tab = 'related'">مواد مرتبطة<span v-if="relatedCount != null">{{ relatedCount.toLocaleString('ar-EG') }}</span></button>
          <button id="asset-tab-technical" role="tab" :aria-selected="tab === 'technical'" :tabindex="tab === 'technical' ? 0 : -1" aria-controls="asset-panel-technical" @click="tab = 'technical'">التفاصيل التقنية</button>
        </div>
        <div v-show="tab === 'links'" id="asset-panel-links" role="tabpanel" aria-labelledby="asset-tab-links" class="asset-links-grid">
          <section><h2>المشاريع المرتبطة</h2><p v-if="!asset.projects?.length" class="asset-muted">لا توجد مشروعات مرتبطة متاحة.</p><ul><li v-for="project in asset.projects || []" :key="project.id"><RouterLink :to="`/projects/${project.id}/assets`" dir="auto">{{ project.name }}</RouterLink><small v-if="projectTypes[project.project_type]">{{ projectTypes[project.project_type] }}</small></li></ul></section>
          <section><h2>المجلدات المرتبطة</h2><p v-if="!asset.occurrences?.length" class="asset-muted">لا توجد مجلدات مرتبطة متاحة.</p><ul><li v-for="occurrence in asset.occurrences || []" :key="occurrence.id"><RouterLink :to="workflowLink(occurrence.project_id, occurrence.id)" dir="auto">{{ occurrence.title }}</RouterLink><small dir="auto">{{ projectName(occurrence.project_id) }}</small></li></ul></section>
          <section><h2>إصدارات المشاريع المرتبطة</h2><p v-if="!asset.versions?.length" class="asset-muted">لا توجد إصدارات مرتبطة متاحة.</p><ul><li v-for="version in asset.versions || []" :key="version.id"><RouterLink :to="workflowLink(version.project_id, version.occurrence_id)">إصدار {{ version.number }}</RouterLink><small dir="auto">{{ projectName(version.project_id) }}</small></li></ul></section>
        </div>
        <div v-show="tab === 'related'" id="asset-panel-related" role="tabpanel" aria-labelledby="asset-tab-related" class="asset-related">
          <p class="asset-muted">تشارك مشروعًا أو وسمًا أو تصنيفًا متاحًا. الارتباط لا يعني تشابه المحتوى بصريًا.</p><p v-if="relatedBusy" role="status">جارٍ تحميل الأصول المرتبطة…</p><p v-else-if="relatedError" class="asset-inline-error" role="alert">{{ relatedError }} <button @click="loadRelated(relatedPage)">إعادة المحاولة</button></p>
          <template v-else><ul v-if="related.length" class="library-results asset-related-grid" aria-label="أصول مرتبطة"><LibraryAssetCard v-for="item in related" :key="item.id" :asset="item" /></ul><p v-else class="asset-muted">لا توجد أصول مرتبطة متاحة.</p><nav v-if="related.length" class="asset-related-pages" aria-label="صفحات الأصول المرتبطة"><button class="mams-button" :disabled="relatedPage <= 1" @click="loadRelated(relatedPage - 1)">السابق</button><span>صفحة {{ relatedPage.toLocaleString('ar-EG') }}</span><button class="mams-button" :disabled="!relatedNext" @click="loadRelated(relatedPage + 1)">التالي</button></nav></template>
        </div>
        <div v-show="tab === 'technical'" id="asset-panel-technical" role="tabpanel" aria-labelledby="asset-tab-technical" class="asset-technical">
          <dl><div><dt>حالة المعالجة</dt><dd>{{ processing[asset.processing_status] || 'غير متاحة' }}</dd></div><div><dt>سلامة الملف</dt><dd>{{ integrity[asset.integrity_status] || 'غير متاحة' }}</dd></div><div><dt>آخر معالجة</dt><dd>{{ date(asset.processed_at) }}</dd></div><div><dt>آخر فحص سلامة</dt><dd>{{ date(asset.integrity_checked_at) }}</dd></div><div><dt>تاريخ التسجيل</dt><dd>{{ date(asset.created_at) }}</dd></div><div><dt>آخر تعديل</dt><dd>{{ date(asset.updated_at) }}</dd></div><div v-if="asset.media_metadata?.image_format"><dt>صيغة الصورة</dt><dd dir="ltr">{{ asset.media_metadata.image_format }}</dd></div><div v-if="asset.media_metadata?.video_codec"><dt>ترميز الفيديو</dt><dd dir="ltr">{{ asset.media_metadata.video_codec }}</dd></div><div v-if="asset.media_metadata?.audio_codec"><dt>ترميز الصوت</dt><dd dir="ltr">{{ asset.media_metadata.audio_codec }}</dd></div></dl>
          <div class="asset-technical-actions"><button v-if="canProcess" class="mams-button" :disabled="actionBusy" @click="mediaAction('process')">إعادة المعالجة</button><button v-if="canEdit && fileAttached" class="mams-button" :disabled="actionBusy" @click="mediaAction('verify')">فحص السلامة</button><button class="mams-button" :disabled="actionBusy" @click="refreshDetails">تحديث الحالة</button></div><p v-if="actionBusy" role="status" class="asset-muted">جارٍ تنفيذ الطلب…</p><p v-if="actionError" role="alert" class="asset-inline-error">{{ actionError }}</p>
        </div>
      </section>
    </template>
    <AssetMetadataEditor v-if="editing && asset" :key="asset.id" :asset="asset" @close="editing = false" @saved="saved" />
  </section>
</template>
