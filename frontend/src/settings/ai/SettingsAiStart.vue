<template>
  <SettingsSection id="ai-start">
    <SettingItem id="ai-enabled" :status="switchStatus.enabled" v-slot="{ control }">
      <input v-bind="control" type="checkbox" v-model="autoTagSettings.enabled" @change="saveAutoTagSwitch('enabled')" />
    </SettingItem>

    <template v-if="autoTagSettings.enabled">
      <SettingItem id="ai-runtime" kind="group" :status="aiRuntimeMessage">
        <p v-if="!aiRuntimeMissing" class="settings-state is-ok">
          {{ autoTagSettings.remoteEnabled ? 'Not needed here, a worker runs the models' : 'Installed' }}
        </p>
        <template v-if="!aiRuntimeMissing && !autoTagSettings.remoteEnabled && aiRuntimeUpdateSize">
          <p class="settings-note">It is older than this version of NekoBooru asks for. Updating downloads {{ aiRuntimeUpdateSize }}, less if most of it is still right.</p>
          <div class="settings-inline">
            <button type="button" class="btn" :disabled="aiRuntimeBusy" @click="updateAiRuntime">{{ aiRuntimeBusy ? 'Updating...' : 'Update AI software' }}</button>
            <button v-if="aiRuntimeBusy" type="button" class="btn btn-danger" @click="cancelAiRuntimeInstall">Cancel</button>
          </div>
        </template>
        <template v-if="aiRuntimeMissing">
          <p class="settings-state is-missing">Not installed. Choose what fits this computer:</p>
          <div class="runtime-choices" role="radiogroup" aria-label="AI software version">
            <label v-for="profile in aiRuntimeProfileRows" :key="profile.id">
              <input type="radio" name="ai-runtime-profile" :value="profile.id" v-model="selectedAiRuntimeProfile" />
              <span>
                <strong>{{ profile.label }}</strong>
                <small>{{ profile.description }}</small>
                <small>Download {{ profile.downloadSize }}. Graphics memory: {{ profile.vram }}.</small>
              </span>
            </label>
          </div>
          <div class="settings-inline">
            <button type="button" class="btn" :disabled="aiRuntimeBusy" @click="startAiRuntimeInstall()">
              {{ aiRuntimeBusy ? 'Installing...' : 'Install AI software' }}
            </button>
            <button v-if="aiRuntimeBusy" type="button" class="btn btn-danger" @click="cancelAiRuntimeInstall">Cancel install</button>
            <button type="button" class="btn btn-secondary" :disabled="recheckingRuntime" @click="recheckAiRuntime">
              {{ recheckingRuntime ? 'Checking...' : 'Check again' }}
            </button>
          </div>
          <details class="settings-details">
            <summary>Install from a command line instead</summary>
            <CopyField class="runtime-command" :value="aiSetupCommand" label="The command" />
          </details>
        </template>
        <div v-if="aiRuntimeJob" class="settings-progress">
          <p>{{ aiRuntimeJob.message || aiRuntimeJob.status }} ({{ aiRuntimeInstallProgress }}%)</p>
          <progress max="100" :value="aiRuntimeInstallProgress" aria-label="AI software install"></progress>
          <details v-if="aiRuntimeJob.output" class="settings-details">
            <summary>Installer output</summary>
            <pre class="settings-output">{{ aiRuntimeJob.output }}</pre>
          </details>
        </div>
      </SettingItem>

      <SettingItem id="ai-status" kind="group">
        <p v-if="enabledModelsMissingDownloads.length" class="settings-warning">
          Ticked but not downloaded yet: {{ names(enabledModelsMissingDownloads) }}. Download them under Models.
        </p>
        <p v-if="missingRuntimeModels.length" class="settings-warning">
          Ticked but missing their software: {{ names(missingRuntimeModels) }}.
        </p>
        <dl class="settings-facts">
          <div><dt>Models in use</dt><dd>{{ enabledModelNames || 'None ticked' }}</dd></div>
          <div><dt>Downloaded</dt><dd>{{ downloadedModelCount }} of {{ modelCatalog.length }} models</dd></div>
          <div><dt>Loaded in memory</dt><dd>{{ loadedModelCount }} of {{ modelCatalog.length }} models</dd></div>
          <div><dt>Runs on</dt><dd>{{ torchSummary }}</dd></div>
          <div>
            <dt>Video support</dt>
            <dd class="settings-state" :class="autoTagStatus.ffmpeg ? 'is-ok' : 'is-missing'">
              {{ autoTagStatus.ffmpeg ? 'Ready' : 'Missing, ffmpeg was not found' }}
            </dd>
          </div>
        </dl>
        <details class="settings-details">
          <summary>Technical details</summary>
          <p class="settings-note">
            Torch {{ effectiveTorch.version || 'not installed' }}. ONNX runtime {{ effectiveOnnxReady ? 'ready' : 'missing' }}.
            {{ torchDeviceDetail }}
          </p>
        </details>
      </SettingItem>
    </template>
  </SettingsSection>
</template>

<script setup>
import { SettingItem, SettingsSection } from '../parts'
import { CopyField } from '../../ui'

const props = defineProps({
  // The object returned by useSettingsRuntime().
  runtime: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsAutoTag().
  autoTag: {
    type: Object,
    required: true,
  },
  // The object returned by useSettingsModels().
  models: {
    type: Object,
    required: true,
  },
})

const {
  selectedAiRuntimeProfile,
  aiRuntimeJob,
  aiRuntimeBusy,
  aiRuntimeMessage,
  recheckingRuntime,
  aiRuntimeProfileRows,
  aiRuntimeInstallProgress,
  aiSetupCommand,
  aiRuntimeUpdateSize,
  startAiRuntimeInstall,
  updateAiRuntime,
  cancelAiRuntimeInstall,
  recheckAiRuntime,
} = props.runtime

const {
  autoTagSettings,
  autoTagStatus,
  switchStatus,
  modelCatalog,
  aiRuntimeMissing,
  effectiveTorch,
  effectiveOnnxReady,
  torchSummary,
  torchDeviceDetail,
  saveAutoTagSwitch,
} = props.autoTag

const {
  downloadedModelCount,
  loadedModelCount,
  missingRuntimeModels,
  enabledModelNames,
  enabledModelsMissingDownloads,
} = props.models

const names = (models) => models.map((model) => model.name).join(', ')
</script>

<style scoped>
.runtime-choices {
  display: grid;
  gap: 0.75rem;
}

.runtime-choices label {
  display: grid;
  grid-template-columns: 1.15rem minmax(0, 1fr);
  gap: 0.85rem;
  cursor: pointer;
}

.runtime-choices strong,
.runtime-choices small {
  display: block;
}

.runtime-choices small {
  color: var(--text-secondary);
  font-size: 0.85rem;
}

.runtime-command :deep(input) {
  font-family: Consolas, 'Courier New', monospace;
}
</style>
