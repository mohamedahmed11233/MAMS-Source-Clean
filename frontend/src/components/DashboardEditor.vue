<script setup>
import { reactive, ref } from 'vue'
import { api } from '../services/api'
import { dashboardDefaults, shortcutDestinations } from '../services/dashboard'
import DashboardImagePicker from './DashboardImagePicker.vue'
import LibraryLookup from './LibraryLookup.vue'
import LoginMediaEditor from './LoginMediaEditor.vue'
import '../dashboard-editor.css'
const props = defineProps({ layout: { type: Object, required: true } })
const emit = defineEmits(['saved', 'cancel'])
const draft = reactive(JSON.parse(JSON.stringify({ ...dashboardDefaults, ...props.layout.settings })))
const busy = ref(false), error = ref(''), selectedProject = ref('')
const projectNames = reactive(Object.fromEntries(props.layout.projects.map(project => [project.id, project.name])))
const conflict = ref(false)
function addProject(project) {
  if (!project || draft.projects.some(card => card.project === project.id) || draft.projects.length >= 6) return
  projectNames[project.id] = project.name
  draft.projects.push({ project: project.id, note: '', image_asset: null })
  selectedProject.value = ''
}
function move(items, index, direction) {
  const target = index + direction
  if (target < 0 || target >= items.length) return
  const [item] = items.splice(index, 1)
  items.splice(target, 0, item)
}
function reset() {
  Object.assign(draft, JSON.parse(JSON.stringify(dashboardDefaults)))
}
async function save() {
  if (busy.value || conflict.value) return
  busy.value = true
  error.value = ''
  try {
    const { data } = await api.put('dashboard-layout/', { expected_revision: props.layout.revision, settings: draft })
    emit('saved', data)
  } catch (failure) {
    conflict.value = failure.response?.status === 409
    error.value = conflict.value ? 'عدّل مدير آخر الداشبورد. أغلق المحرر وحدّث الإعدادات قبل إعادة التعديل.'
      : failure.response?.status === 400 ? 'تحقق من الحقول، وتوفر المشاريع وأن الملفات المختارة صور أو فيديوهات.'
        : failure.response?.status === 403 ? 'التخصيص متاح لمدير النظام فقط.' : 'تعذر حفظ التخصيص. أعد المحاولة.'
  } finally { busy.value = false }
}
</script>
<template>
  <section class="dashboard-editor mams-card" aria-labelledby="dashboard-editor-title">
    <header><div><h2 id="dashboard-editor-title">تخصيص الداشبورد</h2><p>التغييرات مشتركة للمستخدمين، وتظل المشاريع والصور خاضعة لصلاحيات الوصول.</p></div><div class="dashboard-editor-actions"><button type="submit" form="dashboard-customize-form" class="mams-button mams-button-primary" :disabled="busy || conflict">حفظ التخصيص</button><button type="button" class="mams-button" :disabled="busy" @click="$emit('cancel')">إغلاق</button></div></header>
    <p v-if="error" role="alert" class="mams-error">{{ error }}</p>
    <LoginMediaEditor />
    <form id="dashboard-customize-form" @submit.prevent="save">
      <fieldset :disabled="busy || conflict">
        <details open><summary>العناوين والأقسام</summary>
          <div class="dashboard-editor-grid"><label v-for="[key,label] in [['welcome_text','نص الترحيب'],['recent_title','عنوان أحدث المواد'],['quick_title','عنوان الوصول السريع'],['quick_subtitle','وصف الوصول السريع'],['projects_title','عنوان المشاريع']]" :key="key">{{ label }}<input v-model="draft[key]" :required="!['welcome_text','quick_subtitle'].includes(key)" :maxlength="key === 'quick_subtitle' ? 150 : 100" /></label></div>
          <div class="dashboard-editor-actions"><label v-for="[key,label] in [['show_recent','إظهار أحدث المواد'],['show_shortcuts','إظهار الوصول السريع'],['show_projects','إظهار المشاريع']]" :key="key" class="dashboard-editor-check"><input v-model="draft[key]" type="checkbox" />{{ label }}</label></div>
        </details>
        <details open><summary>اختصارات الوصول السريع</summary>
          <article v-for="(card,index) in draft.shortcuts" :key="index" class="dashboard-editor-item">
            <div class="dashboard-editor-grid"><label>اسم الاختصار<input v-model="card.title" required maxlength="100" /></label><label>الوجهة<select v-model="card.to"><option v-for="(label,path) in shortcutDestinations" :key="path" :value="path">{{ label }}</option></select></label><label class="dashboard-editor-wide">الوصف<textarea v-model="card.subtitle" maxlength="250" rows="2" /></label></div>
            <DashboardImagePicker v-model="card.image_asset" :images="layout.images" />
            <div class="dashboard-editor-actions"><button type="button" class="mams-button" :disabled="index === 0" @click="move(draft.shortcuts,index,-1)">لأعلى</button><button type="button" class="mams-button" :disabled="index === draft.shortcuts.length-1" @click="move(draft.shortcuts,index,1)">لأسفل</button><button type="button" class="mams-button" @click="draft.shortcuts.splice(index,1)">إزالة الاختصار</button></div>
          </article>
          <button type="button" class="mams-button" :disabled="draft.shortcuts.length >= 8" @click="draft.shortcuts.push({to:'/library',title:'',subtitle:'',image_asset:null})">إضافة اختصار</button>
        </details>
        <details open><summary>المشاريع المعروضة</summary>
          <label>طريقة العرض<select v-model="draft.project_mode"><option value="automatic">المشاريع النشطة تلقائيًا</option><option value="selected">مشاريع أختارها</option></select></label>
          <template v-if="draft.project_mode === 'selected'">
            <LibraryLookup v-model="selectedProject" kind="project" label="إضافة مشروع للداشبورد" @selected="addProject" />
            <p>حتى 6 مشاريع. <RouterLink to="/workflows">إدارة المشاريع وإنشاء مشروع جديد</RouterLink></p>
          </template>
          <article v-for="(card,index) in draft.projects" v-show="draft.project_mode === 'selected'" :key="card.project" class="dashboard-editor-item">
            <h3>{{ projectNames[card.project] || `مشروع #${card.project}` }}</h3>
            <label>تعليق الداشبورد<textarea v-model="card.note" maxlength="250" rows="2" placeholder="تعليق يظهر على بطاقة المشروع" /></label>
            <small>حالة الإنتاج الأصلية محفوظة في المشروع.</small>
            <DashboardImagePicker v-model="card.image_asset" :images="layout.images" />
            <div class="dashboard-editor-actions"><button type="button" class="mams-button" :disabled="index===0" @click="move(draft.projects,index,-1)">لأعلى</button><button type="button" class="mams-button" :disabled="index===draft.projects.length-1" @click="move(draft.projects,index,1)">لأسفل</button><button type="button" class="mams-button" @click="draft.projects.splice(index,1)">إزالة من الداشبورد</button></div>
          </article>
        </details>
      </fieldset>
      <footer><button type="submit" class="mams-button mams-button-primary" :disabled="busy || conflict">{{ busy ? 'جارٍ الحفظ…' : 'حفظ التخصيص' }}</button><button type="button" class="mams-button" :disabled="busy || conflict" @click="reset">استعادة التصميم الافتراضي</button><button type="button" class="mams-button" :disabled="busy" @click="$emit('cancel')">إلغاء</button></footer>
    </form>
  </section>
</template>
