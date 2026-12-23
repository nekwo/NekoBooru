// The server's disk in words, for its admins.
import { formatBytes } from '../ui'

export const HOW_TO_MAKE_ROOM = 'Give the server a bigger disk, have deleted posts removed for good (in Settings, under Server), or delete accounts that nobody uses any more.'

export function diskRoomText({ freeBytes, totalBytes }) {
  return `${formatBytes(freeBytes)} of ${formatBytes(totalBytes)} are free.`
}
