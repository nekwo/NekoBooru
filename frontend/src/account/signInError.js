// What to tell someone whose sign-in, or change of password, was refused.
export function signInError(error, fallback) {
  if (error?.status === 429) return `Too many attempts. Try again ${waitText(error.retryAfterMs)}.`
  return error?.message || fallback
}

function waitText(ms) {
  if (ms == null) return 'later'
  const seconds = Math.max(1, Math.ceil(ms / 1000))
  if (seconds < 60) return `in ${count(seconds, 'second')}`
  const minutes = Math.ceil(seconds / 60)
  return minutes < 60 ? `in ${count(minutes, 'minute')}` : `in ${count(Math.ceil(minutes / 60), 'hour')}`
}

const count = (number, unit) => `${number} ${unit}${number === 1 ? '' : 's'}`
