// Who is signed in and what they may do. The router opens the sign-in and admin screens itself.
// This is the package's door: other packages import from here only.
import { defineAsyncComponent } from 'vue'

export { useAdminNoticesStore } from './adminNotices.js'
export { useAuthStore } from './auth.js'
export { HOW_TO_MAKE_ROOM, diskRoomText } from './diskRoom.js'
export { default as ManagedLibraryChoice } from './ManagedLibraryChoice.vue'
export { mayDo } from './mayDo.js'
export { default as ShareOffers } from './ShareOffers.vue'
export { useSharesStore } from './shares.js'
export { signInError } from './signInError.js'
// Fetched when an admin is signed in: nobody else needs it.
export const AdminNotices = /* @__PURE__ */ defineAsyncComponent(() => import('./AdminNotices.vue'))
