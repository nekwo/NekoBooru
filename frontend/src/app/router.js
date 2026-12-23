import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../account'
import { useSavedBoorusStore } from '../boorus'
import { usePostsStore } from '../posts'
import { installHomeKeepAlive } from './homeKeepAlive.js'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../account/LoginView.vue'),
    meta: { public: true },
  },
  {
    path: '/sign-up',
    name: 'sign-up',
    component: () => import('../account/SignUpView.vue'),
    meta: { public: true, signedOutOnly: true },
  },
  {
    path: '/terms',
    name: 'terms',
    component: () => import('../account/TermsView.vue'),
    meta: { public: true, hosting: true },
  },
  {
    // Somebody's public booru: nothing is asked about who looks at it.
    path: '/b/:name',
    name: 'public-booru',
    component: () => import('../visitor/VisitorView.vue'),
    meta: { public: true, forAnyone: true },
  },
  {
    // What an invite link opens, code and all; for anyone, like the above.
    path: '/invite',
    name: 'invite',
    component: () => import('../visitor/InviteView.vue'),
    meta: { public: true, forAnyone: true },
  },
  {
    path: '/admin',
    component: () => import('../account/AdminView.vue'),
    redirect: { name: 'admin-users' },
    meta: { requiresAdmin: true },
    children: [
      { path: 'users', name: 'admin-users', component: () => import('../account/AdminUsersView.vue') },
      { path: 'reports', name: 'admin-reports', component: () => import('../account/AdminReportsView.vue'), meta: { hosting: true } },
      { path: 'blocked', name: 'admin-blocked', component: () => import('../account/AdminBlockedView.vue'), meta: { hosting: true } },
      { path: 'log', name: 'admin-log', component: () => import('../account/AdminLogView.vue') },
    ],
  },
  {
    path: '/',
    name: 'home',
    component: () => import('../gallery/HomeView.vue'),
  },
  {
    path: '/post/:id',
    name: 'post',
    component: () => import('../post/PostView.vue'),
  },
  {
    // A booru search result on the post page; only for users who may browse boorus.
    path: '/booru/:site/:id',
    name: 'booru-post',
    component: () => import('../post/BooruPostView.vue'),
    meta: { requiresBooru: true },
  },
  {
    // Other people's NekoBoorus: yours, more to find, what is new on them. Links from
    // other servers lead here, so the page itself says when boorus are turned off.
    path: '/explore/:part(find|new)?',
    name: 'explore',
    component: () => import('../explore/ExploreView.vue'),
  },
  {
    path: '/tags',
    name: 'tags',
    component: () => import('../tags/TagsView.vue'),
  },
  {
    path: '/pools',
    name: 'pools',
    component: () => import('../pools/PoolsView.vue'),
  },
  {
    path: '/pool/:id',
    name: 'pool',
    component: () => import('../pools/PoolView.vue'),
  },
  {
    path: '/upload',
    name: 'upload',
    component: () => import('../upload/UploadView.vue'),
  },
  {
    path: '/stats',
    name: 'stats',
    component: () => import('../stats/StatsView.vue'),
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../settings/SettingsView.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  if (to.meta.forAnyone) return true

  const authStore = useAuthStore()

  // main.js resolves this once before the app mounts; guard against a
  // reload racing that init by resolving it here too if it somehow hasn't.
  if (!authStore.resolved) {
    await authStore.init()
  }

  // Only for a server that other people use; an old address leads somewhere that is there.
  if (to.meta.hosting && authStore.isAuthenticated && !authStore.forOthers) {
    return { name: to.meta.requiresAdmin && authStore.isAdmin ? 'admin-users' : 'home' }
  }

  if (to.meta.public) {
    return to.meta.signedOutOnly && authStore.isAuthenticated ? { name: 'home' } : true
  }

  if (!authStore.isAuthenticated) {
    return { name: 'login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : undefined }
  }

  if (to.meta.requiresAdmin && !authStore.isAdmin) {
    return { name: 'home' }
  }

  if (to.meta.requiresBooru && !authStore.canBrowseBoorus) {
    return { name: 'home' }
  }
  if (authStore.canBrowseBoorus) await useSavedBoorusStore().beforeScreen(to.fullPath)

  return true
})

installHomeKeepAlive(router)

// The sign-in page is where an account ends: nothing it saw stays for the next.
router.afterEach((to) => {
  if (to.name !== 'login') return
  usePostsStore().forgetEverything()
  useSavedBoorusStore().forget()
})

export default router
