import { useAuthStore } from './auth.js'

// Whether an admin lets this account use a part of NekoBooru: 'downloadLinks',
// 'useAi'. A server too old to say allows it. (Boorus have canBrowseBoorus.)
export function mayDo(what) {
  return useAuthStore().user?.may?.[what] !== false
}
