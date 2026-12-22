<template>
  <SettingsSection id="terms">
    <SettingItem id="sign-up" kind="group">
      <router-link to="/admin/users">Open the Users page</router-link>
    </SettingItem>
    <div v-if="state === 'failed'" class="settings-inline">
      <p class="settings-note" role="alert">Could not load the terms.</p>
      <button type="button" class="btn btn-secondary btn-sm" @click="load">Try again</button>
    </div>
    <SettingItem id="terms-enabled" v-slot="{ control }">
      <input v-bind="control" v-model="terms.enabled" type="checkbox" :disabled="state !== 'ready'" />
    </SettingItem>
    <SettingItem id="terms-text" kind="group" v-slot="{ control }">
      <button v-if="state === 'ready' && !terms.text" type="button" class="btn btn-secondary btn-sm" @click="useStartingText">
        Start from an example
      </button>
      <textarea
        v-bind="control"
        v-model="terms.text"
        rows="16"
        aria-label="Text of the terms"
        :placeholder="state === 'loading' ? 'Loading...' : ''"
        :disabled="state !== 'ready'"
      ></textarea>
      <p v-if="problem" class="settings-warning">{{ problem }}</p>
    </SettingItem>
    <SettingsSaveRow label="Save terms" :busy="saving" :dirty="dirty" :disabled="!canSave" :status="status" @save="save" />
  </SettingsSection>
</template>

<script setup>
import { SettingItem, SettingsSaveRow, SettingsSection } from './parts'
import { useSettingsTerms } from './useSettingsTerms.js'

const { terms, dirty, state, saving, status, problem, canSave, load, useStartingText, save } = useSettingsTerms()
</script>
