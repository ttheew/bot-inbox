<script setup>
import Icon from './Icon.vue'
defineProps({ icon: { type: String, default: 'inbox' }, title: String, small: Boolean })
</script>

<template>
  <div class="empty" :class="{ small }">
    <div class="empty-icon"><Icon :name="icon" class="lg" /></div>
    <h3>{{ title }}</h3>
    <p><slot /></p>
    <div v-if="$slots.actions" class="empty-actions"><slot name="actions" /></div>
  </div>
</template>
