<template>
  <SettingsSection id="search-box">
    <SettingItem id="search-while-typing" :status="searchPredictionStatus" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="searchPredictionEnabled" @change="saveSearchPredictionSetting" />
    </SettingItem>
    <SettingItem id="given-names" :status="namePartStatus" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="namePartAutocompleteEnabled" @change="saveNamePartAutocompleteSetting" />
    </SettingItem>
  </SettingsSection>

  <SettingsSection id="search-server">
    <SettingItem id="semantic-search" :status="switchStatus.semanticSearchEnabled" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.semanticSearchEnabled" @change="saveSemanticSearch" />
    </SettingItem>

    <BooruSearchAdminCard />

    <SettingItem id="booru-suggest" :status="switchStatus.booruSuggestEnabled" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.booruSuggestEnabled" @change="saveAutoTagSwitch('booruSuggestEnabled')" />
    </SettingItem>

    <SettingItem id="gelbooru-credentials" kind="group" :status="gelbooruCredentialsMessage">
      <p class="settings-state" :class="autoTagStatus.gelbooruCredentialsConfigured ? 'is-ok' : 'is-missing'">
        {{ autoTagStatus.gelbooruCredentialsConfigured ? 'Saved' : 'Not set up' }}
      </p>
      <div class="settings-inline">
        <input
          v-model="gelbooruUserId"
          type="text"
          inputmode="numeric"
          placeholder="User ID (a number)"
          aria-label="Gelbooru user ID"
          autocomplete="off"
        />
        <input v-model="gelbooruApiKey" type="password" placeholder="API key" aria-label="Gelbooru API key" autocomplete="off" />
        <button
          type="button"
          class="btn btn-secondary"
          :disabled="savingGelbooruCredentials || !gelbooruUserId.trim() || !gelbooruApiKey.trim()"
          @click="saveGelbooruCredentials"
        >
          {{ savingGelbooruCredentials ? 'Saving...' : 'Save credentials' }}
        </button>
        <button
          v-if="autoTagStatus.gelbooruCredentialsConfigured"
          type="button"
          class="btn btn-danger"
          :disabled="savingGelbooruCredentials"
          @click="deleteGelbooruCredentials"
        >Forget</button>
      </div>
    </SettingItem>
  </SettingsSection>
</template>

<script setup>
import BooruSearchAdminCard from '../BooruSearchAdminCard.vue'
import SettingItem from './SettingItem.vue'
import SettingsSection from './SettingsSection.vue'

const props = defineProps({
  // The object returned by useSettingsPreferences().
  prefs: { type: Object, required: true },
  // The object returned by useSettingsAutoTag().
  autoTag: { type: Object, required: true },
})

const {
  searchPredictionEnabled,
  namePartAutocompleteEnabled,
  searchPredictionStatus,
  namePartStatus,
  saveSearchPredictionSetting,
  saveNamePartAutocompleteSetting,
} = props.prefs

const {
  autoTagSettings,
  autoTagStatus,
  switchStatus,
  gelbooruUserId,
  gelbooruApiKey,
  savingGelbooruCredentials,
  gelbooruCredentialsMessage,
  saveAutoTagSwitch,
  saveGelbooruCredentials,
  deleteGelbooruCredentials,
} = props.autoTag

async function saveSemanticSearch() {
  if (!(await saveAutoTagSwitch('semanticSearchEnabled'))) return
  // The search box in the header listens for this.
  window.dispatchEvent(new CustomEvent('nekobooru:semantic-search-setting', {
    detail: { enabled: autoTagSettings.value.semanticSearchEnabled === true },
  }))
}
</script>
