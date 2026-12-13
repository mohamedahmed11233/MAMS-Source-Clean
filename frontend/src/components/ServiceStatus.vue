<script setup>
defineProps({ name: { type: String, required: true }, status: { type: String, default: null } })
</script>

<template>
  <div class="flex items-center justify-between gap-4 border-b border-slate-700 py-5 last:border-0">
    <span class="font-medium" dir="auto">{{ name }}</span>
    <span :class="status === 'ok' ? 'text-emerald-300' : status === 'unavailable' ? 'text-amber-300' : 'text-slate-400'">
      {{ status === 'ok' ? 'متصل' : status === 'unavailable' ? 'غير متاح' : 'لم يُفحص بعد' }}
    </span>
  </div>
</template>
