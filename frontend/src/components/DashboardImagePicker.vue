<script setup>
import { computed, ref } from 'vue'
import AssetPicker from './AssetPicker.vue'
import MediaUpload from './MediaUpload.vue'
const props = defineProps({ modelValue: Number, images: Array })
const emit = defineEmits(['update:modelValue'])
const chosen = ref(null)
const selected = computed(() => props.modelValue ? [chosen.value?.id === props.modelValue ? chosen.value
  : { id: props.modelValue, original_filename: props.images?.find(image => image.id === props.modelValue)?.original_filename || `ملف #${props.modelValue}` }] : [])
function choose(items) { chosen.value = items[0] || null; emit('update:modelValue', items[0]?.id || null) }
function preventSubmit(event) {
  if (event.target.closest('button')) event.preventDefault()
}
</script>
<template>
  <details class="dashboard-image-picker" @click="preventSubmit">
    <summary>الصورة المصغرة {{ modelValue ? '· ملف محدد' : '· بدون صورة' }}</summary>
    <AssetPicker :model-value="selected" label="اختيار صورة أو فيديو من المكتبة" @update:model-value="choose" />
    <button v-if="modelValue" class="mams-button" type="button" @click="$emit('update:modelValue', null)">إزالة الصورة</button>
    <details><summary>رفع صورة إلى المكتبة</summary><MediaUpload @uploaded="asset => choose([asset])" /></details>
    <small>تظهر الصورة عند توفر معاينة مسموح بها. رفع الملف يضيفه إلى المكتبة.</small>
  </details>
</template>
