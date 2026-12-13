<script setup>
import { STATUS_LABELS } from '../api.js'
defineProps({ status: String })
</script>

<template>
  <span class="badge" :class="'st-' + status">{{ STATUS_LABELS[status] || status }}</span>
</template>
