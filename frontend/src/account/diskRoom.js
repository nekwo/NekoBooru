// The server's disk in words, for its admins.
import { formatBytes } from '../ui'

export const HOW_TO_MAKE_ROOM = 'To make room, give the server a bigger disk, move other files off it, or delete accounts that nobody uses any more. '
  + 'Deleting single posts frees nothing, as their files are kept.'

export function diskRoomText({ freeBytes, totalBytes }) {
  return `${formatBytes(freeBytes)} of ${formatBytes(totalBytes)} are free.`
}
