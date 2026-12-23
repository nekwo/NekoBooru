// The admin log in words: what each action the server records means. `about` is
// what it was done to, mostly the name of an account.
import { formatBytes } from '../ui'
import { USER_TICKS } from './userTicks.js'

const SIGN_UP = { off: 'only admins', code: 'people with a code', open: 'anyone' }
const EXTENSION = {
  saveTweetTag: 'post ID as a tag',
  saveTweetUsername: 'username as a tag',
  saveSourcePageUrl: 'page address',
  saveMediaUrl: 'file address',
  saveSemanticAnalysis: 'AI description',
}

const WORDS = {
  account_created: (about) => `added the account ${about}`,
  account_activated: (about) => `let ${about} sign in again`,
  account_deactivated: (about) => `deactivated ${about}`,
  account_deleted: (about) => `deleted the account ${about}`,
  account_may_changed: mayChanged,
  storage_limit_set: storageLimitSet,
  admin_added: (about) => `made ${about} an admin`,
  admin_removed: (about) => `took admin rights from ${about}`,
  password_set: (about) => `set a new password for ${about}`,
  sign_up_mode_set: (about) => `chose who can make an account: ${SIGN_UP[about] || about}`,
  sign_up_code_made: (about) => `made a sign-up code${named(about)}`,
  sign_up_code_withdrawn: (about) => `withdrew a sign-up code${named(about)}`,
  terms_changed: (about) => `changed the terms of use (${about})`,
  server_library_chosen: (about) => `made the library of ${about} the server library`,
  server_library_ended: (about) => `ended the server library, which was that of ${about}`,
  everyone_shares_on: () => 'turned on that everyone shares their uploads',
  everyone_shares_off: () => 'turned off that everyone shares their uploads',
  post_removed: (about) => `removed post ${about}`,
  file_blocked: (about) => `blocked a file (${about})`,
  file_unblocked: (about) => `allowed a blocked file again (${about})`,
  report_dismissed: (about) => `dismissed a report (${about})`,
  server_posts_deleted: (about) => `deleted posts of the server library (${about})`,
  server_tags_changed: (about) => `changed the server library's tags (${about})`,
  remove_metadata_on: () => 'turned on removing metadata from what is added to the server library',
  remove_metadata_off: () => 'turned off removing metadata from what is added to the server library',
  publishing_on: () => 'allowed accounts to publish posts',
  publishing_off: () => 'turned off publishing, which closed every public booru',
  invites_on: () => 'allowed accounts to invite people on other servers',
  invites_off: () => 'turned off invites, which stopped every one of them',
  server_library_invite_made: (about) => `made an invite to the server library${named(about)}`,
  server_library_invite_removed: (about) => `took back an invite to the server library${named(about)}`,
  booru_list_opened: () => 'let boorus of other servers apply for this server’s list',
  booru_list_closed: () => 'stopped taking applications for this server’s list of boorus',
  booru_listed: (about) => `put ${about} on this server’s list of boorus`,
  booru_refused: (about) => `refused to put ${about} on this server’s list of boorus`,
  booru_taken_off_list: (about) => `took ${about} off this server’s list of boorus`,
  server_moved: (about) => `told other servers that this one moved: ${about}`,
  server_not_moved: () => 'took back that this server moved',
  booru_marked_adult: (about) => `marked ${about} on this server’s list as having adult posts`,
  booru_adult_mark_off: (about) => `took the adult mark off ${about} on this server’s list`,
  booru_hidden: (about) => `hid the booru ${about} from everyone here`,
  booru_shown_again: (about) => `let everyone here see the booru ${about} again`,
  deleted_posts_kept: (about) => (about === 'for good' ? 'had deleted posts kept' : `had deleted posts removed for good after ${about}`),
  server_booru_published: (about) => `opened the server library’s public booru “${about}” to everyone`,
  server_booru_changed: (about) => `changed the server library’s public booru “${about}”`,
  server_booru_closed: (about) => `closed the server library’s public booru “${about}”`,
  server_booru_removed: (about) => `removed the server library’s public booru “${about}”`,
  image_cdn_set: (about) => (about === 'off' ? 'turned off the image CDN' : `set the image CDN: ${about.replace(/, (\d+) h$/, ', links work for $1 h')}`),
  for_others_on: () => 'said that other people use this server',
  for_others_off: () => 'said that nobody else uses this server',
  booru_search_on: () => 'turned on booru search',
  booru_search_off: () => 'turned off booru search',
  gelbooru_key_set: () => 'set the Gelbooru key',
  gelbooru_key_removed: () => 'removed the Gelbooru key',
  video_cookies_saved: () => 'saved the cookies for video sites',
  video_cookies_removed: () => 'removed the cookies for video sites',
  video_cookies_for_everyone: () => 'let everyone here use the saved cookies for video sites',
  video_cookies_for_admins: () => 'kept the saved cookies for video sites to admins',
  extension_defaults_changed: (about) => `changed what the browser extension saves: ${about.replace(/\w+/g, (key) => EXTENSION[key] || key)}`,
  ytdlp_updates_set: ytdlpUpdatesSet,
  ytdlp_update_started: (about) => `started updating yt-dlp to ${about === 'latest' ? 'the latest version' : about}`,
  app_updates_set: (about) => `changed which NekoBooru updates are offered: ${about}`,
  server_restart_started: () => 'started a restart of the server',
  server_address_changed: (about) => `changed the server’s network settings: ${about}`,
  data_folder_moved: (about) => `moved the data folder to ${about}`,
  ai_settings_changed: (about) => `changed the AI settings: ${about}`,
  ai_model_defaults_changed: () => 'changed which models each tagging style uses',
  ai_model_deleted: (about) => `deleted the AI model ${about}`,
  ai_packages_install_started: (about) => `started installing the AI software (${about})`,
  worker_token_set: () => 'set the AI worker’s token',
  worker_token_removed: () => 'removed the AI worker’s token',
  huggingface_token_set: () => 'set the Hugging Face token',
  huggingface_token_removed: () => 'removed the Hugging Face token',
  image_cdn_key_renewed: () => 'made a new key for the image CDN, which ended every older link',
}

// An action this page does not know yet is shown as the server calls it.
export function actionInWords({ action, about }) {
  const words = Object.hasOwn(WORDS, action) && WORDS[action]
  return words ? words(about) : [action, about].filter(Boolean).join(': ')
}

const named = (label) => (label ? ` for “${label}”` : '')

// "alice: useAi not allowed"
function mayChanged(about) {
  const [, name, key, allowed] = about.match(/^(.*): (\w+) ((?:not )?allowed)$/s) || []
  const tick = USER_TICKS.find((each) => each.key === key)
  return tick ? `changed what ${name} may do: “${tick.title}” is ${allowed}` : `changed what an account may do (${about})`
}

// "manual", "startup_latest" or "startup_pinned", and the fixed version if one is saved
function ytdlpUpdatesSet(about) {
  const [policy, version] = about.split(' ')
  if (policy === 'startup_latest') return 'had yt-dlp updated to the latest version on startup'
  if (policy === 'startup_pinned') return `had yt-dlp ${version || '(no version chosen)'} installed on startup`
  return `turned off updating yt-dlp on startup${version ? ` (fixed version ${version})` : ''}`
}

// "alice: 5368709120 bytes" or "alice: none"
function storageLimitSet(about) {
  const [, name, bytes] = about.match(/^(.*): (?:(\d+) bytes|none)$/s) || []
  if (name === undefined) return `set a storage limit (${about})`
  return bytes === undefined ? `took away the storage limit of ${name}` : `set the storage limit of ${name} to ${formatBytes(bytes)}`
}
