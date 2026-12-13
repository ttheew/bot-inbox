<script setup>
// An inline message: errors, confirmations and tips. Errors are announced to screen readers.
import Icon from './Icon.vue'
const props = defineProps({ kind: { type: String, default: 'info' }, title: String, compact: Boolean, dismissible: Boolean })
const emit = defineEmits(['dismiss'])
const icons = { error: 'alert', warn: 'alert', success: 'circleCheck', info: 'info' }
</script>

<template>
  <div class="alert" :class="[props.kind, { compact }]" :role="props.kind === 'error' ? 'alert' : 'status'">
    <Icon :name="icons[props.kind] || 'info'" />
    <div class="alert-body">
      <p v-if="title" class="alert-title">{{ title }}</p>
      <p :class="{ 'alert-text': title }"><slot /></p>
    </div>
    <button v-if="dismissible" type="button" class="dismiss" aria-label="Dismiss" @click="emit('dismiss')"><Icon name="x" class="sm" /></button>
  </div>
</template>
