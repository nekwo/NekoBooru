// The server's disk in words, for its admins.
import { formatBytes } from '../ui'

export const HOW_TO_MAKE_ROOM = 'Give the server a bigger disk, or delete accounts that nobody uses any more.'

export function diskRoomText({ freeBytes, totalBytes }) {
  return `${formatBytes(freeBytes)} of ${formatBytes(totalBytes)} are free.`
}
