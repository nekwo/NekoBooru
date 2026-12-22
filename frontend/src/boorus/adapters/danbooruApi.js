// How Danbooru's API is asked, by its search adapter and by the import-time tag
// category lookup (../importing/danbooruCategories.js).
export const DANBOORU_ORIGIN = 'https://danbooru.donmai.us'
export const DANBOORU_FETCH_OPTIONS = { headers: { Accept: 'application/json' }, credentials: 'omit', referrerPolicy: 'no-referrer' }

export async function readJson(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}
