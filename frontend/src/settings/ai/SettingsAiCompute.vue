<template>
  <SettingsSection id="ai-compute">
    <SettingItem id="ai-device" kind="field">
      <template #default="{ control }">
        <select v-bind="control" v-model="autoTagSettings.torchDevice" :disabled="autoTagSettings.remoteEnabled">
          <option value="auto">Automatic</option>
          <option value="gpu">Graphics card only</option>
          <option value="cpu">Processor only</option>
        </select>
      </template>
      <template #after>
        <p class="settings-note">
          {{ autoTagSettings.remoteEnabled ? 'Not used while another computer runs AI.' : `In use now: ${torchSummary}.` }}
        </p>
      </template>
    </SettingItem>

    <SettingItem id="ai-haruka-lite-precision" v-slot="{ control }">
      <input
        v-bind="control"
        type="checkbox"
        v-model="autoTagSettings.harukaLiteFullPrecision"
        :disabled="autoTagSettings.remoteEnabled"
      />
    </SettingItem>

    <SettingItem id="ai-remote" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.remoteEnabled" />
    </SettingItem>

    <template v-if="autoTagSettings.remoteEnabled">
      <SettingItem id="ai-remote-url" kind="group" v-slot="{ control }">
        <div class="settings-inline">
          <input v-bind="control" v-model="autoTagSettings.remoteUrl" :disabled="authStore.managed" type="text" placeholder="http://192.168.1.50:8772" aria-label="Worker address" autocomplete="off" spellcheck="false" />
          <button type="button" class="btn btn-secondary" :disabled="testingWorker || !autoTagSettings.remoteUrl" @click="testWorker">
            {{ testingWorker ? 'Testing...' : 'Save and test' }}
          </button>
        </div>
        <p v-if="authStore.managed" class="settings-note">Whoever runs this server sets the address, with NEKO_TAGGER_WORKER_URL.</p>
        <p class="settings-state" :class="autoTagStatus.remote?.reachable ? 'is-ok' : 'is-missing'" role="status">
          {{ remoteWorkerSummary }}
        </p>
      </SettingItem>

      <SettingItem id="ai-remote-token" kind="group" :status="workerStatus" v-slot="{ control }">
        <p class="settings-state" :class="autoTagStatus.remote?.tokenConfigured ? 'is-ok' : 'is-missing'">
          {{ autoTagStatus.remote?.tokenConfigured ? 'Saved' : 'Not set up' }}
        </p>
        <div class="settings-inline">
          <input v-bind="control" v-model="workerToken" type="password" placeholder="Shared password" aria-label="Worker token" autocomplete="off" />
          <button type="button" class="btn btn-secondary" :disabled="savingWorkerToken || !workerToken.trim()" @click="saveWorkerToken">
            {{ savingWorkerToken ? 'Saving...' : 'Save token' }}
          </button>
          <button
            v-if="autoTagStatus.remote?.tokenConfigured"
            type="button"
            class="btn btn-danger"
            :disabled="savingWorkerToken"
            @click="deleteWorkerToken"
          >Forget</button>
        </div>
      </SettingItem>
    </template>
  </SettingsSection>
</template>

<script setup>
import { useAuthStore } from '../../account'
import { SettingItem, SettingsSection } from '../parts'

const authStore = useAuthStore()

const props = defineProps({
  // The object returned by useSettingsAutoTag().
  autoTag: {
    type: Object,
    required: true,
  },
})

const {
  autoTagSettings,
  autoTagStatus,
  workerToken,
  savingWorkerToken,
  workerStatus,
  testingWorker,
  remoteWorkerSummary,
  torchSummary,
  saveWorkerToken,
  deleteWorkerToken,
  testWorker,
} = props.autoTag
</script>
