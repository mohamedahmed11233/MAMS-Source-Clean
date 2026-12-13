<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../services/api'
const items=ref([]), limits=ref(null), busy=ref(false), error=ref(''), progress=ref(null)
async function load(){try{const {data}=await api.get('admin/login-media/');if(!Array.isArray(data.items)||!Array.isArray(data.formats))throw new Error('Invalid media response');items.value=data.items;limits.value=data;error.value=''}catch{error.value='تعذر تحميل وسائط الدخول.'}}
onMounted(load)
async function upload(event){
 const files=Array.from(event.target.files||[]);event.target.value='';if(busy.value||!limits.value)return
 busy.value=true;error.value=''
 for(const file of files){
  if(items.value.length>=limits.value.max_files||file.size>limits.value.max_bytes||!limits.value.formats.includes('.'+file.name.split('.').pop().toLowerCase())){error.value='تحقق من الصيغة والحجم والعدد المسموح.';break}
  const form=new FormData();form.append('file',file);progress.value=0
  try{const {data}=await api.post('admin/login-media/',form,{timeout:180000,onUploadProgress:e=>{progress.value=e.total?Math.round(e.loaded/e.total*100):null}});items.value=data.items}
  catch{error.value='تعذر نشر الملف. استخدم صورة سليمة أو فيديو MP4 بترميز H.264 أو WebM، ثم أعد المحاولة.';break}
 }
 busy.value=false;progress.value=null
}
async function remove(item){busy.value=true;try{await api.delete(`admin/login-media/${item.id}/`);items.value=items.value.filter(x=>x.id!==item.id);error.value=''}catch{error.value='تعذر إيقاف العرض.'}finally{busy.value=false}}
async function move(index,step){busy.value=true;const next=[...items.value];[next[index],next[index+step]]=[next[index+step],next[index]];try{const {data}=await api.put('admin/login-media/',{ids:next.map(x=>x.id)});items.value=data.items;error.value=''}catch{error.value='تعذر حفظ الترتيب. أعد تحميل القائمة.'}finally{busy.value=false}}
</script>
<template>
 <details open><summary>خلفية تسجيل الدخول — العرض السينمائي</summary>
 <p>ملفات مخصصة منفصلة عن الأرشيف، تظهر لأي زائر قبل تسجيل الدخول. الرفع والترتيب وإيقاف العرض تُحفظ فورًا، مستقلة عن زر حفظ تخصيص الداشبورد.</p>
 <p>تتحرك الصور والفيديوهات تلقائيًا في خلفية الدخول، وتعمل الفيديوهات بدون صوت. ارفع فقط مواد مناسبة للعرض قبل الدخول.</p>
 <p v-if="error" role="alert" class="mams-error">{{error}} <button type="button" :disabled="busy" @click="load">إعادة التحميل</button></p>
 <label v-if="limits">إضافة صور وفيديوهات<input type="file" multiple :accept="limits.formats.join(',')" :disabled="busy||items.length>=limits.max_files" @change="upload" /></label>
 <p v-if="limits">حتى {{limits.max_files}} ملفًا — {{Math.floor(limits.max_bytes/1024/1024)}} ميجابايت للملف. {{limits.formats.join(' / ')}}</p>
 <p v-if="busy" role="status">{{progress!==null?`رفع الملف ${progress}% — ثم التحقق من صلاحيته`:'جارٍ الحفظ…'}}</p>
 <p v-if="!items.length&&!busy">لم تُضف وسائط بعد. ستظهر رسومات التصميم في خلفية تسجيل الدخول.</p>
 <article v-for="(item,index) in items" :key="item.id" class="dashboard-editor-item"><strong dir="auto">{{item.name}}</strong><div class="dashboard-editor-actions"><button type="button" class="mams-button" :disabled="busy||index===0" @click="move(index,-1)">تقديم</button><button type="button" class="mams-button" :disabled="busy||index===items.length-1" @click="move(index,1)">تأخير</button><button type="button" class="mams-button" :disabled="busy" @click="remove(item)">إيقاف العرض</button></div></article>
 <RouterLink to="/login">معاينة تسجيل الدخول ←</RouterLink>
 </details>
</template>
