<template>
  <SettingsSection :id="section">
    <p v-if="blocked" class="settings-note">{{ blocked }}</p>
    <div v-else-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load the public booru.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <p v-else-if="state === 'loading'" class="settings-note" role="status">Loading...</p>
    <template v-else>
      <div v-if="address" class="settings-callout live">
        <strong>Open to everyone at this address</strong>
        <CopyField :value="address" label="Address of the public booru">
          <a :href="address" target="_blank" rel="noopener">Open</a>
        </CopyField>
        <p v-if="shownNow" class="settings-note">Visitors see {{ shownNow.toLocaleString() }} post{{ shownNow === 1 ? '' : 's' }} now.</p>
        <p v-else-if="shownNow === 0" class="settings-warning" role="status">
          Visitors see no posts now. Either none fits your choice, or a tag you chose was deleted from the library:
          then everything stays hidden, so that nothing gets out by accident. Look at the tags and the preview below, then save again.
        </p>
      </div>

      <SettingItem :id="`${prefix}-enabled`" v-slot="{ control }">
        <input v-bind="control" v-model="form.enabled" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-name`" kind="field">
        <template #default="{ control }">
          <input v-bind="control" v-model.trim="form.name" type="text" maxlength="40" placeholder="my-pictures" autocapitalize="off" autocomplete="off" spellcheck="false" @input="form.name = form.name.toLowerCase()" />
        </template>
        <template v-if="form.name" #after>
          <p v-if="nameProblem" class="settings-warning">{{ nameProblem }}</p>
          <p v-else class="settings-note">{{ origin }}/b/<strong>{{ form.name }}</strong></p>
        </template>
      </SettingItem>
      <SettingItem :id="`${prefix}-texts`" kind="group">
        <label class="text">Title<input v-model="form.title" type="text" maxlength="100" /></label>
        <label class="text">Description<textarea v-model="form.description" rows="3" maxlength="2000"></textarea></label>
        <label class="text">Contact<input v-model="form.contact" type="text" maxlength="300" placeholder="https://... or name@example.org" /></label>
      </SettingItem>
      <SettingItem :id="`${prefix}-ratings`" kind="group">
        <div class="ticks">
          <label v-for="[rating, label] in RATINGS" :key="rating">
            <input v-model="form.ratings" type="checkbox" :value="rating" />{{ label }}
          </label>
        </div>
      </SettingItem>
      <SettingItem :id="`${prefix}-tags`" kind="group">
        <div class="which">
          <label><input v-model="form.which" type="radio" :name="`${prefix}-which`" value="tags" />Only posts that have all of these tags</label>
          <input v-if="form.which === 'tags'" v-model="form.requiredTags" type="text" class="tags" placeholder="public" aria-label="Tags a post must have" autocapitalize="off" spellcheck="false" />
          <label><input v-model="form.which" type="radio" :name="`${prefix}-which`" value="everything" />Everything with these ratings, also what is added later</label>
          <p v-if="form.which === 'everything'" class="settings-warning">
            Every new post is public the moment it is added{{ library === 'server' ? ', whoever added it' : '' }}.
          </p>
        </div>
        <label class="text">Never posts with one of these tags<input v-model="form.excludedTags" type="text" autocapitalize="off" spellcheck="false" /></label>
      </SettingItem>
      <SettingItem :id="`${prefix}-metadata`" v-slot="{ control }">
        <input v-bind="control" v-model="form.keepMetadata" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-sources`" v-slot="{ control }">
        <input v-bind="control" v-model="form.showSources" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-search-engines`" v-slot="{ control }">
        <input v-bind="control" v-model="form.searchEngines" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-listed`" v-slot="{ control }">
        <input v-bind="control" v-model="form.listed" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-show-added`" v-slot="{ control }">
        <input v-bind="control" v-model="form.showAdded" type="checkbox" />
      </SettingItem>
      <SettingItem :id="`${prefix}-preview`" kind="group">
        <PublicBooruPreview :preview="preview" :missing="missing" @turn="loadPreview" />
      </SettingItem>

      <div v-if="form.enabled" class="settings-warning keep-in-mind">
        <p><strong>Keep in mind</strong></p>
        <ul>
          <li>Whatever a visitor saves stays with them. Closing the booru or deleting a post only stops new visitors.</li>
          <li>
            You answer for what you show. Rules for adult pictures and for other people’s work differ by country:
            you may need to check visitors’ age, or the maker’s permission.
          </li>
        </ul>
      </div>
      <SettingsSaveRow :label="opening ? 'Save and open to everyone' : 'Save public booru'" :busy="saving" :dirty="dirty" :disabled="!canSave" :status="status" @save="save">
        <button v-if="saved" type="button" class="btn btn-secondary" :disabled="saving" @click="remove">Remove</button>
      </SettingsSaveRow>
      <p v-if="dirty && (missing || nameProblem)" class="settings-note">{{ missing || nameProblem }}</p>
      <SettingsBooruApply :id="`${prefix}-apply`" class="apply" :library="library" :open="Boolean(address)" />
    </template>
  </SettingsSection>
</template>

<script setup>
import { computed, watch } from 'vue'
import { useAuthStore } from '../account'
import { CopyField } from '../ui'
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import PublicBooruPreview from './PublicBooruPreview.vue'
import SettingsBooruApply from './SettingsBooruApply.vue'
import { useSettingsPublicBooru } from './useSettingsPublicBooru.js'

const props = defineProps({
  // Whose posts: 'mine', or 'server' for the server library's.
  library: { type: String, required: true },
})

const section = props.library === 'server' ? 'server-booru' : 'my-booru'
const prefix = props.library === 'server' ? 'server-booru' : 'booru'
const RATINGS = [['safe', 'Safe'], ['sketchy', 'Sketchy'], ['unsafe', 'Unsafe']]
const { origin } = window.location

const {
  state, saved, shownNow, form, dirty, saving, status, missing, nameProblem, preview, opening, canSave, address,
  load, loadPreview, save, remove,
} = useSettingsPublicBooru(props.library)

const auth = useAuthStore()
const blocked = computed(() => {
  if (auth.user?.mayPublish !== true) return 'Allow publishing on this server first.'
  const server = auth.user.serverLibrary
  if (props.library === 'server' && !server) return 'There is no server library. Choose one under Server first.'
  if (props.library === 'mine' && server?.name === auth.user.username) return 'Your library is the server library, so it has one public booru, which admins set up.'
  return ''
})
watch(blocked, () => { if (!blocked.value) load() }, { immediate: true })
</script>

<style scoped>
.live {
  margin-bottom: 1rem;
}

.apply {
  margin-top: 1rem;
}

.text {
  display: grid;
  gap: 0.25rem;
  width: 100%;
  font-size: 0.88rem;
}

.ticks {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem 1.5rem;
}

.which {
  display: grid;
  gap: 0.5rem;
}

.ticks label,
.which label {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}

.which .tags {
  margin-left: 1.6rem;
}

.keep-in-mind {
  margin-top: 1rem;
}

.keep-in-mind ul {
  display: grid;
  gap: 0.35rem;
  margin-top: 0.35rem;
  padding-left: 1.1rem;
}
</style>
