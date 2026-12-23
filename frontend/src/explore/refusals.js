// Why a booru could not be looked at or added, in words.
const WORDS = {
  booru_address_wrong: 'This is not the address of a booru. It looks like https://example.org/b/name, or like an invite link.',
  already_added: 'You have added this booru already.',
  booru_gone: 'There is no booru at this address. It may have been closed, or the invite link was used before: it works only once.',
  booru_unreachable: 'That server does not answer. It may be switched off, or the address has a typing mistake.',
  booru_busy: 'That server has too much to do at the moment. Try again in a minute.',
}

export function inWords(error) {
  if (error?.kind === 'network') return 'Your NekoBooru does not answer. Check your connection, then try again.'
  return WORDS[error?.detail?.code] || error?.message || 'This did not work. Try again.'
}

// "lakes.example/b/lake": who anybody can check, unlike a title.
export function shortAddress(address) {
  try {
    const { host, pathname } = new URL(address)
    return `${host}${pathname === '/' ? '' : pathname}`
  } catch {
    return String(address || '')
  }
}
