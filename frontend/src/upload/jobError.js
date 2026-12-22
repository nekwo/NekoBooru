import { refusalText } from '../posts'

// Why an upload job stopped, in words: the server's refusals as everywhere else.
export function jobErrorText(job) {
  return refusalText(job?.error) || job?.error?.message || job?.message
}
