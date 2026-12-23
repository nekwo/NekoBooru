// An id nobody else has. Not crypto.randomUUID(): over plain http, as from another
// device at home, browsers do not have it.
export function randomId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
}
