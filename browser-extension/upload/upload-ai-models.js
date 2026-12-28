// Upload popup: the AI model registry and the helpers built on it - the
// Anime / Realistic profiles, the flag keys, the id -> flag map and the
// runtime packages each model needs.
//
// The server owns the registry (GET /api/auto-tags/registry, from
// backend/app/ai/auto_tagger/registry.py); loadAiModelRegistry() fetches it
// before the AI controls render. The copy below is only the fallback for a
// server that cannot be reached or predates the endpoint, and
// tests/test_auto_tags_api_models.py fails when it drifts from what the server
// serves. Adding a tagger model needs no change in this file beyond that copy.
//
// Plain script sharing upload.html's global scope; loaded before upload.js.

const AI_MODEL_REGISTRY_FALLBACK = /* registry:start */{
  "flags": [
    {
      "key": "wdEnabled",
      "name": "WD Tagger",
      "label": "WD",
      "description": "Broad booru-style image and sampled video-frame tags.",
      "defaultEnabled": true
    },
    {
      "key": "pixaiEnabled",
      "name": "PixAI Tagger v0.9",
      "label": "PixAI",
      "description": "Fast PixAI/Danbooru anime and illustration tags.",
      "defaultEnabled": false
    },
    {
      "key": "characterModelEnabled",
      "name": "Camie Tagger v2",
      "label": "Camie",
      "description": "Anime character, copyright/source, artist, and rating tags.",
      "defaultEnabled": false
    },
    {
      "key": "clEnabled",
      "name": "CL Tagger v2",
      "label": "CL",
      "description": "SigLIP2 Danbooru tagger with a 108k-tag character/copyright/general vocabulary.",
      "defaultEnabled": false
    },
    {
      "key": "harukaEnabled",
      "name": "Haruka Tagger",
      "label": "Haruka",
      "description": "EVA02 Danbooru tagger with a 98k-tag vocabulary covering characters, copyrights and artists.",
      "defaultEnabled": false
    },
    {
      "key": "harukaLiteEnabled",
      "name": "Haruka Lite",
      "label": "Haruka Lite",
      "description": "Haruka Tagger in a third of the memory, with nearly the same tags. Use it instead of the full one.",
      "defaultEnabled": false
    },
    {
      "key": "booruLookupEnabled",
      "name": "Booru series lookup",
      "label": "Booru lookup",
      "lookup": true,
      "description": "Look a recognised character up on Danbooru and add its series. Makes a network call; results are cached.",
      "defaultEnabled": false
    },
    {
      "key": "qwenEnabled",
      "name": "Qwen semantic backend",
      "label": "Qwen",
      "description": "Higher-level semantic analysis using the selected Qwen backend.",
      "defaultEnabled": false
    },
    {
      "key": "ocrEnabled",
      "name": "TrOCR Printed",
      "label": "OCR",
      "description": "Visible captions, subtitles, and meme text from images or frames.",
      "defaultEnabled": false
    },
    {
      "key": "whisperEnabled",
      "name": "Whisper Small",
      "label": "audio",
      "videoOnly": true,
      "description": "Speech, music, and audio transcript signals from videos.",
      "defaultEnabled": false
    }
  ],
  "flagKeys": [
    "wdEnabled",
    "pixaiEnabled",
    "characterModelEnabled",
    "clEnabled",
    "harukaEnabled",
    "harukaLiteEnabled",
    "booruLookupEnabled",
    "qwenEnabled",
    "ocrEnabled",
    "whisperEnabled",
    "semanticPoliticalEnabled"
  ],
  "mirroredFlags": {
    "semanticPoliticalEnabled": "qwenEnabled"
  },
  "models": [
    {
      "id": "wd",
      "name": "WD Tagger",
      "repoId": "SmilingWolf/wd-eva02-large-tagger-v3",
      "purpose": "Booru-style image and sampled video-frame tags",
      "downloadSize": "~1.2 GB",
      "vramRequirement": "~0.5-1.5 GB",
      "settingKey": "wdEnabled",
      "pipelineLabel": "Enable by default for booru tags",
      "pipelineDescription": "Runs on images and sampled video frames. Best baseline for visual library tags.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "pixai",
      "name": "PixAI Tagger v0.9",
      "repoId": "deepghs/pixai-tagger-v0.9-onnx",
      "purpose": "Fast Danbooru-style anime/illustration tags from PixAI Tagger v0.9",
      "downloadSize": "~1.3 GB",
      "vramRequirement": "~0.5-1.5 GB",
      "settingKey": "pixaiEnabled",
      "pipelineLabel": "Enable by default for PixAI anime tags",
      "pipelineDescription": "Runs fast PixAI/Danbooru anime tags on images and sampled video frames.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "camie",
      "name": "Camie Tagger v2",
      "repoId": "Camais03/camie-tagger-v2",
      "purpose": "Anime character, copyright, artist, rating, and broad tag coverage",
      "downloadSize": "~800 MB",
      "vramRequirement": "~0.5-2 GB",
      "settingKey": "characterModelEnabled",
      "pipelineLabel": "Enable by default for character/source tags",
      "pipelineDescription": "Adds anime characters, copyright/source tags, artist tags, and rating evidence.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "cl",
      "name": "CL Tagger v2",
      "repoId": "cella110n/cl_tagger_v2",
      "purpose": "SigLIP2 Danbooru tagger with a 108k-tag character/copyright/general vocabulary",
      "downloadSize": "~2.3 GB",
      "vramRequirement": "~2-3 GB",
      "settingKey": "clEnabled",
      "pipelineLabel": "Enable by default for CL Tagger v2 tags",
      "pipelineDescription": "SigLIP2 tagger with a 108k-tag Danbooru vocabulary. Gated model: accept its licence on Hugging Face and save a token before downloading.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "haruka",
      "name": "Haruka Tagger",
      "repoId": "KaraKaraWitch/haruka-tagger",
      "purpose": "EVA02 Danbooru tagger with a 98k-tag general/character/copyright/artist vocabulary",
      "downloadSize": "~835 MB",
      "vramRequirement": "~1-2 GB",
      "settingKey": "harukaEnabled",
      "pipelineLabel": "Enable by default for Haruka Tagger tags",
      "pipelineDescription": "EVA02 tagger with a 98k-tag Danbooru vocabulary covering characters, copyrights and artists.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "haruka_lite",
      "name": "Haruka Lite",
      "repoId": "alpindale/haruka-compressed",
      "purpose": "Haruka Tagger at 8 bits: nearly the same tags in a third of the memory",
      "downloadSize": "~190 MB",
      "vramRequirement": "~0.5-1.2 GB",
      "settingKey": "harukaLiteEnabled",
      "pipelineLabel": "Enable by default for Haruka Lite tags",
      "pipelineDescription": "Haruka Tagger for machines with little memory. Use it instead of Haruka Tagger, not next to it.",
      "runtimePackages": [
        "onnxruntime",
        "numpy",
        "pillow"
      ]
    },
    {
      "id": "qwen",
      "name": "Qwen2.5-VL 7B Instruct",
      "repoId": "Qwen/Qwen2.5-VL-7B-Instruct",
      "purpose": "Semantic video/edit understanding, political context, and natural-language evidence",
      "downloadSize": "~15-17 GB",
      "vramRequirement": "~14-18 GB fp16, 24 GB comfortable",
      "role": "semantic",
      "settingKey": "qwenEnabled",
      "pipelineLabel": "Enable by default for semantic tags",
      "pipelineDescription": "Uses image plus OCR/transcript context for higher-level edit and scene meaning.",
      "runtimePackages": [
        "transformers",
        "torch",
        "qwen_vl_utils"
      ]
    },
    {
      "id": "qwen_gguf_q4",
      "name": "Qwen3-VL 8B GGUF Q4",
      "repoId": "Qwen/Qwen3-VL-8B-Instruct-GGUF",
      "purpose": "Fast local semantic image/video-frame understanding through llama.cpp GGUF",
      "downloadSize": "~6.4 GB",
      "vramRequirement": "~6-8 GB, 8-12 GB comfortable",
      "role": "semantic",
      "settingKey": "qwenEnabled",
      "pipelineLabel": "Enable by default for semantic tags",
      "pipelineDescription": "Uses Qwen3-VL GGUF Q4 through llama.cpp for faster low-memory semantic tags.",
      "runtimePackages": [
        "llama_cpp"
      ]
    },
    {
      "id": "qwen_gguf_q8",
      "name": "Qwen3-VL 8B GGUF Q8",
      "repoId": "Qwen/Qwen3-VL-8B-Instruct-GGUF",
      "purpose": "Higher-quality local semantic image/video-frame understanding through llama.cpp GGUF",
      "downloadSize": "~10.0 GB",
      "vramRequirement": "~10-12 GB, 12-16 GB comfortable",
      "role": "semantic",
      "settingKey": "qwenEnabled",
      "pipelineLabel": "Enable by default for semantic tags",
      "pipelineDescription": "Uses Qwen3-VL GGUF Q8 through llama.cpp for higher-quality semantic tags.",
      "runtimePackages": [
        "llama_cpp"
      ]
    },
    {
      "id": "ocr",
      "name": "TrOCR Printed",
      "repoId": "microsoft/trocr-base-printed",
      "purpose": "Text extraction from meme/edit frames and subtitles",
      "downloadSize": "~1.3 GB",
      "vramRequirement": "~1-2 GB",
      "settingKey": "ocrEnabled",
      "pipelineLabel": "Enable by default for text extraction",
      "pipelineDescription": "Reads visible captions, subtitles, and meme text from representative frames.",
      "runtimePackages": [
        "transformers",
        "torch"
      ]
    },
    {
      "id": "whisper",
      "name": "Whisper Small",
      "repoId": "openai/whisper-small",
      "purpose": "Speech/audio transcript signals for AMVs and edits",
      "downloadSize": "~1 GB",
      "vramRequirement": "~1-2 GB",
      "settingKey": "whisperEnabled",
      "pipelineLabel": "Enable by default for audio transcripts",
      "pipelineDescription": "Extracts speech from video audio for AMVs, edits, narration, and spoken context.",
      "runtimePackages": [
        "transformers",
        "transformers_pipeline",
        "torch"
      ]
    }
  ],
  "profiles": {
    "anime": {
      "models": {
        "wdEnabled": false,
        "pixaiEnabled": true,
        "characterModelEnabled": true,
        "clEnabled": false,
        "harukaEnabled": false,
        "harukaLiteEnabled": false,
        "booruLookupEnabled": false,
        "qwenEnabled": false,
        "ocrEnabled": true,
        "whisperEnabled": true,
        "semanticPoliticalEnabled": false
      },
      "tuning": {
        "generalThreshold": 0.35,
        "characterThreshold": 0.45,
        "maxTags": 40,
        "videoMaxTags": 40,
        "videoMaxFrames": 4
      },
      "qwenReplaces": []
    },
    "realistic": {
      "models": {
        "wdEnabled": true,
        "pixaiEnabled": false,
        "characterModelEnabled": false,
        "clEnabled": false,
        "harukaEnabled": false,
        "harukaLiteEnabled": false,
        "booruLookupEnabled": false,
        "qwenEnabled": false,
        "ocrEnabled": true,
        "whisperEnabled": true,
        "semanticPoliticalEnabled": false
      },
      "tuning": {
        "generalThreshold": 0.5,
        "characterThreshold": 0.6,
        "maxTags": 18,
        "videoMaxTags": 20,
        "videoMaxFrames": 4
      },
      "qwenReplaces": [
        "wdEnabled"
      ]
    }
  },
  "defaultSemanticPrompt": "Return compact JSON with keys: tags, safety, rationale, safety_reason, confidence.\nUse snake_case tags only.\n\nSemantic description:\n- The rationale should be a direct factual caption of the visible content. Describe clothing garments, pose, setting, text, and audio/transcript evidence. When describing adult or NSFW visual content, respond plainly with a clear safety classification. If the content is erotic or sexually suggestive, say so plainly and explain why. Do not euphemize visible adult content, but do not invent details that are not visible. If lewd, sketchy, unsafe, or nsfw, explain the concrete visual reason: visible or emphasized body parts, nudity or partial nudity, transparent/tight/revealing garments, lingerie, swimwear, cleavage, underboob, sideboob, pose, framing, explicit acts, and why the safety rating was selected. Do not rely only on suggestive pose. Do not mention sampled frame counts, frame labels, contact sheets, timestamps, or model sampling mechanics.\n\nExample expected rationale style:\n\"A single woman with long black hair and brown eyes is shown in a video. She wears a white lace bra and matching panties, revealing her breasts and cleavage. She smiles at the camera while sitting indoors, sometimes touching her head or hair, occasionally resting her hand on her chest or stomach. The setting appears to be an indoor room with soft lighting. Visible details include a mole under her mouth, bare shoulders, and her navel. The content is explicitly erotic due to the revealing lingerie, prominent cleavage, and suggestive poses.\"\n\nSafety values:\n- Use safety unsafe for any nudity (exposed breasts, nipples, genitals, or bare buttocks), sexual acts, or other explicit NSFW/adult erotic content; sketchy for suggestive or revealing content without nudity (lingerie, swimwear, cleavage, suggestive poses); and safe for ordinary SFW content. Rate what is visible, not what the existing tags or rating say. safety_reason should briefly explain the classification based only on visible evidence. confidence must be low, medium, or high.\n\nTags in priority order:\n- Return 6-28 useful searchable tags supported by the image, frame, OCR, transcript, or source page.\n- For video frame collections or contact sheets, compare the sampled frames in order and infer temporal context, but describe it as the video/content, and do not output metadata tags or mention metadata such as frame_1, frame_2, three_frames, timestamps, contact_sheet, or sampled_frame.\n- When model tag hints are provided, use only their visual tags as grounding. Prefer specific animal type, ear, horn, tail, and clothing hints unless the image clearly contradicts them. Do not output named character, franchise, copyright, or source tags, and do not mention guessed identities in the rationale.\n- Start with directly visible tags: media type, exact pose/action, subject count, male/female/girl/boy, setting, objects, actions, expression, hair color, eye color, framing, text/audio presence, and meme/edit format.\n- Always include the main visible pose or action as a searchable tag when clear, such as lying, sitting, standing, kneeling, crouching, squatting, walking, running, jumping, dancing, sleeping, stretching, arms_up, looking_at_viewer, or selfie.\n- Decompose clothing into specific garments and attributes. Name the garment type separately from pattern or theme. Example cow_print_outfit, bikini, swimsuit, would all be included.\n- Do not confuse animal ears types or horns for clothing, or horns for ears. Tag what is visibly present, such as animal_ears, cow_horns, white_horns, tail, or cow_tail.\n- Add frequent or matching primary colors for the scene or clothing, hair color, eye color, standout accessories, exact pose, and anything visually distinctive.\n- Include screenshot, photo, video, image, or gif when they fit.\n- If lewd or nsfw explain what is erotic about it with concrete visible evidence, not only pose.\n- Add semantic/context tags only when supported: political_edit, meme_edit, amv, music_video, captioned, protest, politician, propaganda, music, edit, has_text, text_overlay, has_speech, swastika, sonnenrad, black_sun, national_socialism, hammer_and_sickle, communism."
}/* registry:end */

let aiModelRegistry = AI_MODEL_REGISTRY_FALLBACK

async function loadAiModelRegistry() {
  try {
    const res = await NekoAuth.authFetch(`${instanceUrl}/api/auto-tags/registry`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const payload = await res.json()
    if (payload && Array.isArray(payload.flags) && payload.profiles) aiModelRegistry = payload
  } catch (e) {
    // Keep the fallback: an older server, or one that is not up yet.
  }
  return aiModelRegistry
}

const AI_TAG_PROFILE_LABELS = {
  anime: 'Anime / Booru',
  anime_image: 'Anime / Booru Image',
  anime_video: 'Anime / Booru Video',
  realistic: 'Realistic',
  realistic_image: 'Realistic Image',
  realistic_video: 'Realistic Video',
  custom: 'Custom',
}

// A profile's built-in stack and thresholds for one media type. Booru lookup
// is a setting, not a model, so it stays out (see booruLookupEnabled in upload.js).
function aiTagProfileSettings(rootProfileId, isVideo) {
  const profile = aiModelRegistry.profiles?.[rootProfileId]
  if (!profile) return null
  const settings = {}
  aiModelRegistry.flags.forEach((flag) => {
    if (flag.lookup) return
    settings[flag.key] = profile.models?.[flag.key] === true && (!flag.videoOnly || isVideo)
  })
  Object.entries(aiModelRegistry.mirroredFlags || {}).forEach(([mirror, source]) => {
    settings[mirror] = settings[source] === true
  })
  const tuning = profile.tuning || {}
  settings.generalThreshold = tuning.generalThreshold
  settings.characterThreshold = tuning.characterThreshold
  settings.maxTags = isVideo ? tuning.videoMaxTags : tuning.maxTags
  if (isVideo) settings.videoMaxFrames = tuning.videoMaxFrames
  return settings
}

// anime / realistic resolve to their image or video variant; custom runs the
// checkboxes as they are.
function aiTagProfile(profileId) {
  if (profileId === 'anime' || profileId === 'realistic') {
    return {
      label: AI_TAG_PROFILE_LABELS[profileId],
      resolve: () => `${profileId}_${mediaType === 'video' ? 'video' : 'image'}`,
    }
  }
  const variant = /^(anime|realistic)_(image|video)$/.exec(profileId || '')
  if (variant) {
    return { label: AI_TAG_PROFILE_LABELS[profileId], settings: aiTagProfileSettings(variant[1], variant[2] === 'video') }
  }
  if (profileId === 'custom') return { label: AI_TAG_PROFILE_LABELS.custom, settings: null }
  return null
}

// Flags a profile turns off when Qwen runs (Realistic: Qwen replaces WD).
function aiTagProfileQwenReplaces(rootProfileId) {
  return aiModelRegistry.profiles?.[rootProfileId]?.qwenReplaces || []
}

function applyExtensionModelDefaults(modelDefaults = {}) {
  if (!modelDefaults || typeof modelDefaults !== 'object') return
  if (Object.prototype.hasOwnProperty.call(modelDefaults, 'booruLookupEnabled')) {
    setBooruLookup(modelDefaults.booruLookupEnabled)
  }
  const keys = aiModelRegistry.flagKeys.filter((key) => key !== 'booruLookupEnabled')
  keys.forEach((key) => {
    if (!Object.prototype.hasOwnProperty.call(modelDefaults, key)) return
    const enabled = modelDefaults[key] === true
    autoTagModelOverrides[key] = enabled
    autoTagSettings[key] = enabled
  })
  Object.entries(aiModelRegistry.mirroredFlags || {}).forEach(([mirror, source]) => {
    if (
      Object.prototype.hasOwnProperty.call(modelDefaults, source) &&
      !Object.prototype.hasOwnProperty.call(modelDefaults, mirror)
    ) {
      const enabled = modelDefaults[source] === true
      autoTagModelOverrides[mirror] = enabled
      autoTagSettings[mirror] = enabled
    }
  })
}

function registryModel(id) {
  return aiModelRegistry.models.find((model) => model.id === id)
}

function modelSettingKey(id) {
  return registryModel(id)?.settingKey || `${id}Enabled`
}

function isSemanticModel(model) {
  return model?.role === 'semantic' || registryModel(model?.id)?.role === 'semantic'
}

function visibleAiModels(models) {
  const selectedSemantic = autoTagSettings.semanticModelId || autoTagSavedSettings.semanticModelId || autoTagStatus.semanticModelId || 'qwen'
  return models.filter((model) => !isSemanticModel(model) || model.id === selectedSemantic)
}

function dependenciesForModel(model) {
  if (!model) return []
  return registryModel(model.id)?.runtimePackages || model.runtimePackages || []
}

function modelPipelineDescription(id) {
  return registryModel(id)?.pipelineDescription || 'Use this model in the auto-tagging pipeline.'
}

function modelInfoTitle(model) {
  return [
    model.name,
    model.purpose,
    modelPipelineDescription(model.id),
    `Download size: ${model.downloadSize || 'Unknown'}`,
    `VRAM: ${model.vramRequirement || 'Unknown'}`,
    `Runtime: ${model.runtimeAvailable ? 'ready' : 'missing'}`,
    `Memory: ${model.loaded ? 'loaded' : 'not loaded'}`,
    model.providers?.length ? `Provider: ${model.providers.join(', ')}` : null,
  ].filter(Boolean).join('\n')
}

function profileDefaultStack(profileId) {
  const defaults = extensionUploadDefaults?.modelDefaults?.profileDefaults
  const stack = defaults && typeof defaults === 'object' ? defaults[profileId] : null
  return stack && typeof stack === 'object' ? stack : {}
}

function resolveAiTagProfileId(profileId) {
  const profile = aiTagProfile(profileId) || aiTagProfile('anime')
  return profile.resolve ? profile.resolve() : profileId
}
