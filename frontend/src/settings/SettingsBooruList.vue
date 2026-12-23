<template>
  <!-- Applying is frozen: only where it was in use already. -->
  <SettingsSection v-if="inUse" id="booru-list">
    <SettingsSwitch id="booru-list-taking" :how="TAKING">
      <p v-if="appliedAt" class="settings-note">Others apply at <strong>{{ appliedAt }}</strong>. If they reach this server at another address, open this page there, then turn this off and on.</p>
    </SettingsSwitch>
    <SettingItem id="booru-list-entries" kind="group" :status="status">
      <p v-if="state === 'loading'" class="settings-note" role="status">Loading...</p>
      <div v-else-if="state === 'failed'" class="settings-inline">
        <p class="settings-note" role="alert">Could not load the list.</p>
        <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
      </div>
      <template v-else>
        <template v-for="{ title, none, entries, choicesFor } in groups" :key="title">
          <h5>{{ title }}</h5>
          <p v-if="!entries.length" class="settings-note">{{ none }}</p>
          <ul v-else class="settings-entries">
            <li v-for="entry in entries" :key="entry.id">
              <div>
                <strong>{{ entry.title || entry.address }}</strong>
                <small>
                  <a v-if="linkTo(entry.address)" :href="linkTo(entry.address)" target="_blank" rel="noopener noreferrer nofollow">{{ entry.address }}</a>
                  <template v-else>{{ entry.address }}</template><template v-if="entry.at">, asked on {{ day(entry.at) }}</template><template v-if="entry.adult">, has adult posts</template>
                </small>
                <p v-if="entry.note" class="settings-note">“{{ entry.note }}”</p>
                <p v-if="entry.problem" class="settings-warning">
                  <strong>{{ entry.problem === 'closed' ? 'This booru is closed.' : 'Its server does not answer.' }}</strong>
                  Nobody is shown it until it answers again; then it is back by itself.
                  <template v-if="entry.checkedAt">It last answered on {{ day(entry.checkedAt) }}.</template>
                </p>
                <p v-if="isChanged(entry)" class="settings-warning">
                  <strong>This booru has changed.</strong>
                  <template v-if="entry.titleBefore"> It was called “{{ entry.titleBefore }}” when you listed it.</template>
                  <template v-if="entry.movedFrom"> Its server was at {{ entry.movedFrom }} and moved. It signed that with the key known here.</template>
                  <template v-if="entry.adultAdded"> It has adult posts now, and is marked so.</template>
                </p>
                <p v-if="entry.saysNotAdult" class="settings-note">It says that it has no adult posts any more. The mark stays until you take it off.</p>
                <p v-if="entry.keyChanged" class="settings-warning">
                  <strong>This may not be the same server as before.</strong> It signs with another key than the one known for this address.
                  That happens when somebody sets their server up again, and also when the address has a new owner.
                  Look at the booru, and ask its owner in another way if you are not sure.
                </p>
              </div>
              <span class="settings-inline">
                <button
                  v-for="[state, label, adult] in choicesFor(entry)"
                  :key="label"
                  type="button"
                  class="btn btn-sm"
                  :class="{ 'btn-secondary': state !== 'listed' || entry.state === 'listed' }"
                  :disabled="busy"
                  :aria-label="`${label}: ${entry.title || entry.address}`"
                  @click="decide(entry, state, adult)"
                >{{ label }}</button>
              </span>
            </li>
          </ul>
        </template>
      </template>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { publishingApi } from '../api'
import { linkFrom } from '../posts'
import { serverTime } from '../ui'
import { SettingItem, SettingsSection } from './parts'
import SettingsSwitch from './SettingsSwitch.vue'
import { useSettingsBooruList } from './useSettingsBooruList.js'

// The address applications must be for: the one this server had when an admin turned it on.
const appliedAt = ref('')
function isTaking({ taking, address }) {
  appliedAt.value = taking ? address : ''
  return taking === true
}
const TAKING = {
  read: async () => isTaking(await publishingApi.getListSwitch()),
  write: async (wanted) => isTaking(await publishingApi.setListSwitch(wanted)),
  done: (on) => (on ? 'Others can apply now.' : 'Nobody can apply any more. The list stays as it is.'),
}

const { state, asked, listed, turnedDown, busy, status, load, decide } = useSettingsBooruList()

// Whether anybody can apply or did. Once shown it stays, also when the last of it is turned off.
const emit = defineEmits(['in-use'])
const inUse = ref(false)
onMounted(async () => {
  const [taking] = await Promise.all([TAKING.read().catch(() => true), load()])
  if (!taking && state.value === 'ready' && !asked.value.length && !listed.value.length && !turnedDown.value.length) return
  inUse.value = true
  emit('in-use')
})

// Each choice: the state it gives an entry, the button's words and, if it changes that, the adult mark.
const PUT_ON = ['listed', 'Put on the list']
const isChanged = (entry) => Boolean(entry.titleBefore || entry.adultAdded || entry.movedFrom)
const choicesForListed = (entry) => [
  ...(isChanged(entry) ? [['listed', 'I have seen it']] : []),
  ...(entry.saysNotAdult ? [['listed', 'Take the adult mark off', false]] : []),
  ['removed', 'Take off the list'],
]
const groups = computed(() => [
  { title: 'Waiting for you', none: 'Nobody is waiting.', entries: asked.value, choicesFor: () => [PUT_ON, ['refused', 'Refuse']] },
  { title: 'On the list', none: 'The list is empty.', entries: listed.value, choicesFor: choicesForListed },
  ...(turnedDown.value.length ? [{ title: 'Refused or taken off', entries: turnedDown.value, choicesFor: () => [PUT_ON] }] : []),
])

const linkTo = (address) => linkFrom(address).url
const day = (time) => serverTime(time).toLocaleDateString(undefined, { dateStyle: 'medium' })
</script>

<style scoped>
h5 {
  color: var(--text-primary);
  font-size: 0.95rem;
}

.settings-entries .settings-warning {
  margin-top: 0.4rem;
}
</style>
