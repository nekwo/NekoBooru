import { formatFileSize, ownFileUrl } from '../ui'

export const MEDIA_OPTIMIZE_PROFILES = [
  {
    id: 'fidelity',
    label: 'Fidelity',
    badge: 'Best quality',
    description: 'Retains source dimensions and gives motion-heavy video a generous bitrate budget.',
  },
  {
    id: 'balanced',
    label: 'Balanced',
    badge: 'Recommended',
    description: 'High visual quality with practical storage savings for everyday library use.',
  },
  {
    id: 'compact',
    label: 'Compact',
    badge: 'Maximum savings',
    description: 'Smaller delivery files for previews, mobile access, and constrained storage.',
  },
  {
    id: 'social',
    label: 'Social / X',
    badge: 'Compatible MP4',
    description: 'Keeps source dimensions when accepted and creates an H.264/AAC MP4 for social uploads.',
  },
]

function cappedSide(current, cap, fallback) {
  const parsed = Math.round(Number(current || 0))
  if (parsed >= 64) return Math.min(parsed, cap)
  return fallback
}

function sourceRelativeVideoBudget(currentBitrate, ratio, fallback) {
  const parsed = Math.round(Number(currentBitrate || 0))
  if (parsed < 256) return fallback
  const audioAllowance = parsed >= 1200 ? 128 : 96
  return Math.max(350, Math.round((parsed * ratio) - audioAllowance))
}

export function mediaOptimizeProfileSettings(
  profileId,
  {
    imageMaxSide = 0,
    videoMaxSide = 0,
    videoBitrateKbps = 0,
  } = {},
) {
  const currentBitrate = Math.round(Number(videoBitrateKbps || 0))

  if (profileId === 'social') {
    return {
      imageMaxDimension: cappedSide(imageMaxSide, 8192, 2160),
      imageQuality: 100,
      videoMaxDimension: cappedSide(videoMaxSide, 1920, 1920),
      videoBitrateKbps: currentBitrate >= 256 ? currentBitrate : 5000,
    }
  }

  if (profileId === 'fidelity') {
    return {
      imageMaxDimension: cappedSide(imageMaxSide, 8192, 2160),
      imageQuality: 94,
      videoMaxDimension: cappedSide(videoMaxSide, 8192, 2160),
      videoBitrateKbps: sourceRelativeVideoBudget(currentBitrate, 0.92, 10000),
    }
  }

  if (profileId === 'compact') {
    return {
      imageMaxDimension: cappedSide(imageMaxSide, 1200, 1200),
      imageQuality: 82,
      videoMaxDimension: cappedSide(videoMaxSide, 720, 720),
      videoBitrateKbps: sourceRelativeVideoBudget(currentBitrate, 0.62, 3000),
    }
  }

  return {
    imageMaxDimension: cappedSide(imageMaxSide, 1600, 1600),
    imageQuality: 88,
    videoMaxDimension: cappedSide(videoMaxSide, 1080, 1080),
    videoBitrateKbps: sourceRelativeVideoBudget(currentBitrate, 0.78, 6000),
  }
}

export function mediaOptimizeSavings(oldSize, newSize) {
  const before = Number(oldSize || 0)
  const after = Number(newSize || 0)
  const bytes = Math.max(0, before - after)
  const increaseBytes = Math.max(0, after - before)
  const delta = after - before
  const percent = before > 0 ? Math.max(0, Math.round((bytes / before) * 100)) : 0
  const increasePercent = before > 0 ? Math.max(0, Math.round((increaseBytes / before) * 100)) : 0
  return { before, after, bytes, increaseBytes, delta, percent, increasePercent }
}

export function mediaOptimizeProfileLabel(profileId) {
  if (profileId === 'custom') return 'Custom controls'
  return MEDIA_OPTIMIZE_PROFILES.find((profile) => profile.id === profileId)?.label || 'Balanced'
}

export const OPTIMIZABLE_IMAGES = ['.jpg', '.jpeg', '.png', '.webp', '.gif']
export const OPTIMIZABLE_VIDEOS = ['.mp4', '.webm']

// How the viewer shows a file with this extension.
export function mediaKind(extension) {
  const value = String(extension || '').toLowerCase()
  if (OPTIMIZABLE_VIDEOS.includes(value)) return 'video'
  return value === '.gif' ? 'gif' : 'image'
}

export function estimatedVideoBitrateKbps(post) {
  const duration = Number(post?.duration || 0)
  const bytes = Number(post?.fileSize || 0)
  return duration > 0 && bytes > 0 ? Math.round((bytes * 8) / duration / 1000) : 0
}

export function storageChangeLabel(savings) {
  return savings.increaseBytes > 0 ? `+${savings.increasePercent}%` : `-${savings.percent}%`
}

export function socialSizeLabel(savings) {
  if (savings.increaseBytes > 0) return `X-compatible MP4 · ${formatFileSize(savings.increaseBytes)} larger`
  if (savings.bytes > 0) return `X-compatible MP4 · ${savings.percent}% smaller`
  return 'X-compatible MP4 · same storage size'
}

// Why an X-compatible copy came out larger than its source.
export function optimizeGrowthExplanation(item) {
  const codec = { av1: 'AV1', vp9: 'VP9', hevc: 'HEVC', h265: 'HEVC' }[String(item?.sourceCodec || '').toLowerCase()]
  return codec
    ? `${codec} stores video more efficiently than X’s H.264 target. This copy prioritizes visual quality, so some size growth is expected.`
    : 'The X-compatible copy prioritizes visual quality. Review the storage increase before setting it.'
}

// The stored file in the shape of a preview, for when no smaller copy was made.
export function currentFileAsPreview(post) {
  return {
    postId: post.id,
    status: 'source',
    previewUrl: ownFileUrl(post),
    extension: post.extension,
    oldSize: Number(post.fileSize || 0),
    newSize: Number(post.fileSize || 0),
    oldWidth: post.width,
    oldHeight: post.height,
    width: post.width,
    height: post.height,
  }
}
