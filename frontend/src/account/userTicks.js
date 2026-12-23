// What an admin allows account by account, by the server's names for it.
export const USER_TICKS = [
  {
    key: 'browseBoorus',
    title: 'Browse boorus',
    text: 'Search other booru sites and import from them, as long as booru search is on in Settings.',
    without: 'no boorus',
  },
  {
    key: 'downloadLinks',
    title: 'Download from links',
    text: 'Give the server the address of a picture or video to fetch, also from video sites.',
    without: 'no links',
  },
  {
    key: 'useAi',
    title: 'Use AI',
    text: 'Have the AI tag and describe posts. It works on this server’s processor or graphics card.',
    without: 'no AI',
  },
  {
    key: 'addToServerLibrary',
    hosting: true, // Only there while other people use the server.
    title: 'Add to the server library',
    text: 'Upload into the library that every account sees, and change what they added there.',
    with: 'server library',
    adminsAlways: true,
  },
]

// The few words that tell an account from an ordinary one.
export function differencesOf(user) {
  if (!user.may) return ''
  return USER_TICKS
    .map((tick) => (user.may[tick.key] ? tick.with : tick.without))
    .filter(Boolean)
    .join(', ')
}
