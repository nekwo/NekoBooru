// The choices for a smaller copy: a profile, or sizes and quality set by hand.
// The post page and the gallery's batch panel use the same ones, and what was
// chosen last is remembered for both.
import { computed, ref, watch } from 'vue'
import { mediaOptimizeProfileLabel, mediaOptimizeProfileSettings } from './mediaOptimize.js'

const STORAGE_KEY = 'nekobooru.mediaOptimize.v5'
const FALLBACK = {
  profile: 'balanced',
  imageMaxDimension: 1600,
  imageQuality: 88,
  videoMaxDimension: 1080,
  videoBitrateKbps: 6000,
}

function loadSaved() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}')
    const settings = { ...FALLBACK }
    if (['fidelity', 'balanced', 'compact', 'social', 'custom'].includes(saved.profile)) settings.profile = saved.profile
    for (const key of ['imageMaxDimension', 'imageQuality', 'videoMaxDimension', 'videoBitrateKbps']) {
      if (Number.isFinite(Number(saved[key]))) settings[key] = Number(saved[key])
    }
    return settings
  } catch {
    return { ...FALLBACK }
  }
}

function presetOptions(current, targets, currentLabel, targetLabel) {
  return [
    ...(current >= 64 ? [{ value: String(current), label: currentLabel }] : []),
    ...targets
      .filter((target) => !current || target < current)
      .map((target) => ({ value: String(target), label: targetLabel(target) })),
    { value: 'custom', label: 'Custom' },
  ]
}

function sizeOptions(current, noun) {
  return presetOptions(current, [2160, 1440, 1080, 720, 480],
    `Current ${noun} max (${current}px)`, (target) => `${target}px max side`)
}

function bitrateOptions(current) {
  return presetOptions(current, [8000, 6000, 4000, 2500, 1500, 1000, 750, 500],
    `Current estimated bitrate (${current} kbps)`, (target) => `${target} kbps`)
}

// `source` holds getters for the largest side and bitrate in the media at hand,
// 0 when there is none of that kind. `nouns` name it in the size menus.
export function useOptimizeControls({ source, nouns }) {
  const saved = loadSaved()
  const profile = ref(saved.profile)
  const imageMaxDimension = ref(saved.imageMaxDimension)
  const imageQuality = ref(saved.imageQuality)
  const videoMaxDimension = ref(saved.videoMaxDimension)
  const videoBitrateKbps = ref(saved.videoBitrateKbps)
  const imagePreset = ref('custom')
  const videoPreset = ref('custom')
  const videoBitratePreset = ref('custom')

  const profileName = computed(() => mediaOptimizeProfileLabel(profile.value))
  const isSocial = computed(() => profile.value === 'social')
  const imagePresetOptions = computed(() => sizeOptions(source.imageMaxSide(), nouns.image))
  const videoPresetOptions = computed(() => sizeOptions(source.videoMaxSide(), nouns.video))
  const videoBitratePresetOptions = computed(() => bitrateOptions(source.videoBitrateKbps()))

  function markCustom() {
    profile.value = 'custom'
  }

  function applyPreset(preset, target) {
    const value = Number(preset.value)
    if (preset.value !== 'custom' && value >= 64) target.value = Math.round(value)
    markCustom()
  }

  function applyProfile(id) {
    const settings = mediaOptimizeProfileSettings(id, {
      imageMaxSide: source.imageMaxSide(),
      videoMaxSide: source.videoMaxSide(),
      videoBitrateKbps: source.videoBitrateKbps(),
    })
    profile.value = id
    imagePreset.value = 'custom'
    videoPreset.value = 'custom'
    videoBitratePreset.value = 'custom'
    imageMaxDimension.value = settings.imageMaxDimension
    imageQuality.value = settings.imageQuality
    videoMaxDimension.value = settings.videoMaxDimension
    videoBitrateKbps.value = settings.videoBitrateKbps
  }

  // A profile's sizes depend on the media, so work them out again for new media.
  function refreshProfile() {
    if (profile.value !== 'custom') applyProfile(profile.value)
  }

  // What the server is asked for, or null when no limit is set at all.
  function requestFor(postIds) {
    const limit = (value) => (Number(value || 0) >= 64 ? Math.round(Number(value)) : null)
    const request = {
      postIds,
      imageMaxDimension: limit(imageMaxDimension.value),
      imageQuality: Math.max(1, Math.min(100, Math.round(Number(imageQuality.value) || 85))),
      videoMaxDimension: limit(videoMaxDimension.value),
      videoBitrateKbps: limit(videoBitrateKbps.value),
      socialCompatible: isSocial.value,
    }
    const hasLimit = request.imageMaxDimension || request.videoMaxDimension || request.videoBitrateKbps
    return hasLimit || request.socialCompatible ? request : null
  }

  // Any change makes an earlier preview out of date.
  function onChange(callback) {
    watch([
      imageMaxDimension, imageQuality, videoMaxDimension, videoBitrateKbps,
      profile, imagePreset, videoPreset, videoBitratePreset,
    ], callback)
  }

  onChange(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        profile: profile.value,
        imageMaxDimension: imageMaxDimension.value,
        imageQuality: imageQuality.value,
        videoMaxDimension: videoMaxDimension.value,
        videoBitrateKbps: videoBitrateKbps.value,
      }))
    } catch {
      // localStorage unavailable
    }
  })

  return {
    profile,
    profileName,
    isSocial,
    imageMaxDimension,
    imageQuality,
    videoMaxDimension,
    videoBitrateKbps,
    imagePreset,
    videoPreset,
    videoBitratePreset,
    imagePresetOptions,
    videoPresetOptions,
    videoBitratePresetOptions,
    applyImagePreset: () => applyPreset(imagePreset, imageMaxDimension),
    applyVideoPreset: () => applyPreset(videoPreset, videoMaxDimension),
    applyVideoBitratePreset: () => applyPreset(videoBitratePreset, videoBitrateKbps),
    applyProfile,
    refreshProfile,
    markCustom,
    requestFor,
    onChange,
  }
}
