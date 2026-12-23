import { accountApi } from './account.js'
import { postsApi } from './posts.js'
import { uploadsApi } from './uploads.js'
import { autoTagsApi } from './autoTags.js'
import { tagsApi } from './tags.js'
import { settingsApi } from './settings.js'
import { authApi } from './auth.js'
import { adminApi } from './admin.js'
import { booruSearchApi } from './booruSearch.js'
import { serverLibraryApi } from './serverLibrary.js'

export { imageCdnApi } from './imageCdn.js'
export { publicBooruApi } from './publicBooru.js'
export { publishingApi } from './publishing.js'
export { savedBoorusApi } from './savedBoorus.js'

// Every call to our own server, as one object over the per-area files. This is
// the package's door: other packages import from here only.
export const api = {
  ...accountApi,
  ...postsApi,
  ...uploadsApi,
  ...autoTagsApi,
  ...tagsApi,
  ...settingsApi,
  ...authApi,
  ...adminApi,
  ...booruSearchApi,
  ...serverLibraryApi,
}

export default api
