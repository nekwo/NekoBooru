// The server keeps time in UTC and mostly sends it without saying so, which a
// browser reads as local time. Everything that shows a time from the server
// reads it here.
const HAS_TIME = /\d[T ]\d\d:/
const HAS_ZONE = /(Z|[+-]\d\d:?\d\d)$/i

export function serverTime(value) {
  const text = String(value ?? '')
  return new Date(HAS_TIME.test(text) && !HAS_ZONE.test(text) ? `${text.replace(' ', 'T')}Z` : value)
}
