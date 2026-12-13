<script setup>
defineProps({ name: { type: String, required: true } })

const outlinePaths = {
  delete: 'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7M14 10v7',
  expand_more: 'm6 9 6 6 6-6',
}
</script>

<template>
  <svg v-if="outlinePaths[name]" class="mams-icon" width="1em" height="1em" viewBox="0 0 24 24"
       fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="outlinePaths[name]" />
  </svg>
  <span v-else class="mams-icon" aria-hidden="true">{{ name }}</span>
</template>
