<template>
  <SettingsSection id="image-cdn">
    <div v-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load the settings of the image CDN.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <template v-else>
      <SettingItem id="cdn-enabled">
        <template #default="{ control }">
          <input v-bind="control" v-model="form.enabled" type="checkbox" :disabled="state !== 'ready'" />
        </template>
        <template v-if="form.enabled" #after>
          <p class="settings-warning">
            Whoever has a link to a picture can open it until the link runs out, without an account.
            If you or anybody stops sharing a library, links given out before still work for up to {{ lasts }}.
            A deleted post can stay at the CDN as long, unless it is Cloudflare and set up below.
          </p>
        </template>
      </SettingItem>
      <SettingItem id="cdn-address" kind="field" v-slot="{ control }">
        <input v-bind="control" v-model="form.address" type="url" placeholder="https://pics.example.org" spellcheck="false" :disabled="state !== 'ready'" />
      </SettingItem>
      <SettingItem id="cdn-link-hours" kind="field" v-slot="{ control }">
        <input v-bind="control" v-model.number="form.linkHours" type="number" min="1" max="168" step="1" :disabled="state !== 'ready'" />
      </SettingItem>
      <SettingItem id="cdn-cloudflare" kind="group">
        <label class="settings-sublabel" for="cdn-zone">Zone ID</label>
        <input id="cdn-zone" v-model="form.cloudflareZone" type="text" autocomplete="off" spellcheck="false" :disabled="state !== 'ready'" />
        <label class="settings-sublabel" for="cdn-token">API token</label>
        <input
          id="cdn-token"
          v-model="form.cloudflareToken"
          type="password"
          autocomplete="new-password"
          :placeholder="tokenSet ? 'One is saved. Type another to replace it.' : ''"
          :disabled="state !== 'ready'"
        />
        <p v-if="tokenSet" class="settings-note">Empty the zone ID and save to forget the token.</p>
      </SettingItem>
      <SettingsSaveRow label="Save image CDN" :busy="busy === 'save'" :dirty="dirty" :disabled="state !== 'ready' || Boolean(problem) || Boolean(busy)" :status="status" @save="save" />
      <p v-if="dirty && problem" class="settings-note">{{ problem }}</p>

      <SettingItem id="cdn-test" class="after-save" kind="group" :status="testStatus">
        <button type="button" class="btn btn-secondary" :disabled="dirty || !form.address || Boolean(busy)" @click="test">
          {{ busy === 'test' ? 'Testing...' : 'Test the CDN' }}
        </button>
        <p v-if="dirty" class="settings-note">Save first: the test uses what is saved.</p>
      </SettingItem>
      <SettingItem id="cdn-new-key" kind="group" :status="keyStatus">
        <button type="button" class="btn btn-danger" :disabled="!savedEnabled || Boolean(busy)" @click="newKey">
          {{ busy === 'key' ? 'Making a key...' : 'Make a new key' }}
        </button>
      </SettingItem>
    </template>
  </SettingsSection>
</template>

<script setup>
import { onMounted } from 'vue'
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import { useSettingsImageCdn } from './useSettingsImageCdn.js'

const { state, form, tokenSet, savedEnabled, dirty, busy, status, testStatus, keyStatus, problem, lasts, load, save, test, newKey } = useSettingsImageCdn()

onMounted(load)
</script>

<style scoped>
.after-save {
  margin-top: 1rem;
}
</style>
