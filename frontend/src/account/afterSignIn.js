// Where to go once someone is signed in: the page they were sent away from, or the posts.
import { useRoute, useRouter } from 'vue-router'

export function useAfterSignIn() {
  const route = useRoute()
  const router = useRouter()
  return () => router.replace(typeof route.query.redirect === 'string' ? route.query.redirect : '/')
}
