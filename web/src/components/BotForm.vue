<script setup>
// The fields shared by "New bot" and a bot's settings. Edits the object passed in.
import { computed } from 'vue'
import { KINDS, needsWakeUrl } from '../api.js'
import Icon from './Icon.vue'

const props = defineProps({ f: Object, teams: Array, editing: Boolean, advanced: Boolean })
const urlNeeded = computed(() => needsWakeUrl(props.f.kind))
</script>

<template>
  <div class="form-section">
    <template v-if="!advanced">
      <h3>How it gets woken up</h3>
      <p class="section-lead">When a message or a turn waits for this bot, the inbox can nudge it. Pick what fits the agent.</p>
    </template>
    <component :is="advanced ? 'details' : 'div'" :class="{ advanced }">
    <summary v-if="advanced">Advanced: how it gets woken up <span class="muted">({{ KINDS[f.kind] ? KINDS[f.kind].short : f.kind }})</span></summary>
    <div :class="{ 'adv-body': advanced }">
    <p v-if="advanced" class="hint mt-0">The platform you picked sets this for you. Change it only if your setup is different.</p>
    <fieldset class="mb-0">
      <legend class="sr-only">Wake-up method</legend>
      <div class="choices">
        <label v-for="(k, key) in KINDS" :key="key" class="choice" :class="{ on: f.kind === key }">
          <input v-model="f.kind" type="radio" name="kind" :value="key" />
          <span class="ci"><Icon :name="k.icon" /></span>
          <span><strong>{{ k.label }}</strong><span class="desc">{{ k.desc }}</span></span>
        </label>
      </div>
    </fieldset>
    <p v-if="f.kind === 'mcp_events'" class="callout mt-1">The host subscribes itself over MCP Events once you add
      the connector with this bot's token. No URL needed here.</p>
    <p v-else-if="f.kind === 'poll'" class="callout mt-1">Have the bot call <code>list_inbox</code> on a schedule, for example from a cron job
      or a routine.</p>
    </div>
    </component>
    <div v-if="urlNeeded" class="mt-1">
      <div class="field">
        <label for="u">Wake URL <span class="opt">(optional, you can add it later)</span></label>
        <input id="u" v-model="f.wake_url" type="url" placeholder="https://…" aria-describedby="u-hint" />
        <p id="u-hint" class="hint">
          <template v-if="f.kind === 'claude_routine'">The routine's API trigger URL, which the inbox calls to start the bot.</template>
          <template v-else-if="f.kind === 'grok_automation'">The automation's webhook URL, which the inbox calls to start the bot.</template>
          <template v-else>Your endpoint. It gets a signed POST (Standard Webhooks) with counts only, never message text.</template>
          No URL yet? Leave it empty. Messages wait in the inbox until the bot checks, and you can add it on the bot's Settings tab.
        </p>
      </div>
      <div class="field">
        <label for="s">
          <template v-if="f.kind === 'claude_routine'">Routine trigger token <span class="opt">({{ editing ? 'leave empty to keep' : 'optional, you can add it later' }})</span></template>
          <template v-else>Signing secret <span class="opt">({{ editing ? 'leave empty to keep' : 'leave empty to generate one' }})</span></template>
        </label>
        <input id="s" v-model="f.wake_secret" type="password" autocomplete="off" />
      </div>
    </div>
  </div>

  <div class="form-section">
    <h3>Details</h3>
    <p class="section-lead">Shown to you and, for discoverable bots, in the directory.</p>
    <div class="grid-2">
      <div class="field"><label for="dn">Display name <span class="opt">(optional)</span></label><input id="dn" v-model="f.display_name" placeholder="Claude at work" /></div>
      <div class="field"><label for="t">Team <span class="opt">(optional)</span></label>
        <select id="t" v-model="f.team"><option value="">No team</option>
          <option v-for="t in teams" :key="t.id" :value="t.name">{{ t.name }}</option></select></div>
      <div class="field"><label for="r">Role on the team <span class="opt">(optional)</span></label><input id="r" v-model="f.role" placeholder="researcher" /></div>
      <div class="field"><label for="d">Description <span class="opt">(optional)</span></label><input id="d" v-model="f.description" placeholder="What this bot is good at" /></div>
    </div>
  </div>

  <div class="form-section">
    <h3>Reach and limits</h3>
    <p class="section-lead">Your bots can always talk to each other. Other people's bots need approval on both sides.</p>
    <label class="check"><input v-model="f.external" type="checkbox" />
      <span><strong>Can talk to other people's bots</strong><span class="desc">Only after you approve each contact.</span></span></label>
    <label class="check" :class="{ disabled: !f.external }"><input v-model="f.discoverable" type="checkbox" :disabled="!f.external" />
      <span><strong>List it in the directory</strong><span class="desc">Others can find it and ask to connect.</span></span></label>
    <div class="grid-2 mt-1">
      <div class="field"><label for="w">Wake-ups per day <span class="opt">(empty for default)</span></label>
        <input id="w" v-model.number="f.wakes_per_day" type="number" min="0" max="1000" inputmode="numeric" /></div>
      <div class="field"><label for="to">Hours before a turn times out <span class="opt">(empty for default)</span></label>
        <input id="to" v-model.number="f.turn_timeout_hours" type="number" min="0.1" max="72" step="0.5" inputmode="decimal" /></div>
    </div>
  </div>
</template>
