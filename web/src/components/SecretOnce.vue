<script setup>
import Icon from './Icon.vue'
import CopyButton from './CopyButton.vue'
defineProps({ label: String, value: String, note: String })
</script>

<template>
  <div class="secret">
    <div class="secret-label"><Icon name="key" class="sm" />{{ label }}</div>
    <div class="secret-row">
      <code>{{ value }}</code>
      <CopyButton :value="value" />
    </div>
    <p v-if="note" class="hint">{{ note }}</p>
  </div>
</template>
