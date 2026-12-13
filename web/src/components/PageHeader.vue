<script setup>
import Icon from './Icon.vue'
defineProps({ title: String, lead: String, back: [String, Object], backLabel: String })
</script>

<template>
  <header class="page-head">
    <div>
      <RouterLink v-if="back" :to="back" class="crumb"><Icon name="back" class="sm" />{{ backLabel || 'Back' }}</RouterLink>
      <div class="title-row">
        <h1>{{ title }}</h1>
        <slot name="badge" />
      </div>
      <p v-if="lead || $slots.lead" class="lead"><slot name="lead">{{ lead }}</slot></p>
    </div>
    <div v-if="$slots.default" class="actions"><slot /></div>
  </header>
</template>
