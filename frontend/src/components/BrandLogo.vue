<script setup>
defineProps({ src: { type: String, default: '' }, decorative: Boolean })
defineEmits(['error'])
</script>

<template>
  <span class="brand-logo" :class="{ 'brand-logo-original': src === '/logos/main.png' }" :aria-hidden="decorative || undefined">
    <img v-if="src" :src="src" :alt="decorative ? '' : 'شعار قياده المنطقه جـ'" draggable="false" @error="$emit('error')" />
    <span v-else class="brand-logo-fallback" dir="ltr" :role="decorative ? undefined : 'img'" :aria-label="decorative ? undefined : 'MAMS'">M</span>
  </span>
</template>

<style scoped>
:where(.brand-logo) { display:inline-block; position:relative; width:44px; height:44px; flex-shrink:0; overflow:hidden; border-radius:50%; }
.brand-logo-fallback { display:grid; width:100%; height:100%; place-items:center; background:#111827; color:#fff; font-size:.65em; font-weight:600; }
.brand-logo img { display:block; width:100%; height:100%; object-fit:contain; }
/* Crop only the supplied artwork's outer margins; preserve the original file. */
.brand-logo-original img { position:absolute; width:190%; max-width:none; height:auto; left:-45%; top:-31%; }
</style>
