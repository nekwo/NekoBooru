const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run with: node browser-extension/upload/upload-ai-models.test.js
// upload-ai-models.js is a plain popup script; load it the way upload.html does,
// with the globals it reads from upload.js stubbed.

function loadModels({ mediaType = 'image', fetchResult } = {}) {
  const source = fs.readFileSync(path.join(__dirname, 'upload-ai-models.js'), 'utf8')
  const booruLookups = []
  const context = vm.createContext({
    mediaType,
    instanceUrl: 'http://127.0.0.1:1',
    autoTagSettings: {},
    autoTagSavedSettings: {},
    autoTagStatus: {},
    autoTagModelOverrides: {},
    extensionUploadDefaults: {},
    setBooruLookup: (value) => booruLookups.push(value),
    NekoAuth: {
      authFetch: async () => {
        if (fetchResult instanceof Error) throw fetchResult
        return { ok: true, json: async () => fetchResult }
      },
    },
  })
  const api = vm.runInContext(`${source}
;({ aiTagProfile, resolveAiTagProfileId, applyExtensionModelDefaults, modelSettingKey, dependenciesForModel,
    isSemanticModel, aiTagProfileQwenReplaces, loadAiModelRegistry, registry: () => aiModelRegistry })`, context)
  return { api, context, booruLookups }
}

async function main() {
  const { api, context, booruLookups } = loadModels()

  // A profile is the served model stack plus this media type's own additions.
  const plain = (value) => JSON.parse(JSON.stringify(value))
  const animeImage = plain(api.aiTagProfile('anime_image').settings)
  assert.equal(animeImage.pixaiEnabled, true)
  assert.equal(animeImage.wdEnabled, false)
  assert.deepEqual(plain(api.aiTagProfile('anime_video').settings), { ...animeImage, whisperEnabled: true, videoMaxFrames: 4 })
  assert.equal(api.aiTagProfile('custom').settings, null)
  assert.equal(api.resolveAiTagProfileId('anime'), 'anime_image')
  assert.equal(loadModels({ mediaType: 'video' }).api.resolveAiTagProfileId('realistic'), 'realistic_video')
  assert.deepEqual(plain(api.aiTagProfileQwenReplaces('realistic')), ['wdEnabled'])
  assert.deepEqual(plain(api.aiTagProfileQwenReplaces('anime')), [])

  assert.equal(api.modelSettingKey('camie'), 'characterModelEnabled')
  assert.equal(api.modelSettingKey('qwen_gguf_q8'), 'qwenEnabled')
  assert.deepEqual(plain(api.dependenciesForModel({ id: 'whisper' })), ['transformers', 'transformers_pipeline', 'torch'])
  assert.equal(api.isSemanticModel({ id: 'qwen_gguf_q4' }), true)
  assert.equal(api.isSemanticModel({ id: 'wd' }), false)

  // Saved defaults seed every registry flag; booru lookup goes through its setter.
  api.applyExtensionModelDefaults({ clEnabled: true, qwenEnabled: true, booruLookupEnabled: true })
  assert.deepEqual(plain(context.autoTagModelOverrides), { clEnabled: true, qwenEnabled: true, semanticPoliticalEnabled: true })
  assert.deepEqual(booruLookups, [true])

  // A server registry replaces the fallback; an unreachable server keeps it.
  const served = { ...plain(api.registry()), models: [{ id: 'new_model', settingKey: 'newModelEnabled', runtimePackages: ['x'] }] }
  const online = loadModels({ fetchResult: served }).api
  await online.loadAiModelRegistry()
  assert.equal(online.modelSettingKey('new_model'), 'newModelEnabled')
  const offline = loadModels({ fetchResult: new Error('offline') }).api
  await offline.loadAiModelRegistry()
  assert.equal(offline.modelSettingKey('camie'), 'characterModelEnabled')

  console.log('upload-ai-models tests passed')
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
