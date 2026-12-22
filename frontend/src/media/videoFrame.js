// One frame of a video as a PNG.

export function drawFrame(video) {
  if (!video?.videoWidth || !video.videoHeight) return null
  const canvas = document.createElement('canvas')
  canvas.width = video.videoWidth
  canvas.height = video.videoHeight
  const context = canvas.getContext('2d')
  if (!context) return null
  context.drawImage(video, 0, 0, canvas.width, canvas.height)
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
}

// The same moment of a copy that may be read, for a video shown from an address
// whose pictures a page cannot.
export async function frameAt(src, seconds) {
  const video = document.createElement('video')
  video.muted = true
  video.preload = 'auto'
  try {
    const ready = happens(video, 'loadeddata')
    video.src = src
    await ready
    if (seconds > 0) {
      const there = happens(video, 'seeked')
      video.currentTime = seconds
      await there
    }
    return await drawFrame(video)
  } finally {
    video.removeAttribute('src')
    video.load()
  }
}

function happens(video, event) {
  return new Promise((resolve, reject) => {
    video.addEventListener(event, resolve, { once: true })
    video.addEventListener('error', () => reject(new Error('The video could not be read.')), { once: true })
  })
}
