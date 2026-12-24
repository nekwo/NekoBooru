// @vitest-environment jsdom
import AI_MODEL_REGISTRY from '../ai/aiModelRegistry.fixture.json'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RouterView, createMemoryHistory, createRouter } from 'vue-router'

const MODELS = [
  { id: 'wd', name: 'WD Tagger', repoId: 'SmilingWolf/wd', purpose: 'Booru tags', downloaded: true, loaded: false, runtimeAvailable: true, status: 'tagging_ready' },
  { id: 'qwen', name: 'Qwen2.5-VL', repoId: 'Qwen/Qwen2.5-VL', purpose: 'Semantic', role: 'semantic', downloaded: false, loaded: false, runtimeAvailable: false, status: 'tagging_ready' },
]

vi.mock('../api', () => {
  const api = {
    getStorage: vi.fn(async () => ({ used: 1536, limit: null })),
    getLeftOverUploads: vi.fn(async () => ({ count: 0, bytes: 0 })),
    exportLibraryUrl: '/api/account/export',
    getHosting: vi.fn(async () => ({ forOthers: true, inUse: [] })),
    getDeletedPosts: vi.fn(async () => ({ days: null })),
    getServerLibrary: vi.fn(async () => ({ name: null, everyoneShares: false, removeMetadata: true })),
    getUsers: vi.fn(async () => [{ id: 1, username: 'neko' }, { id: 2, username: 'gallery' }, { id: 3, username: 'gone', isActive: false }]),
    getSettings: vi.fn(async () => ({ data_dir: '/srv/neko', host: '127.0.0.1', port: 8000, database_path: '/srv/neko/db.sqlite', posts_dir: '', thumbs_dir: '' })),
    getExtensionSettings: vi.fn(async () => ({ saveTweetTag: true })),
    updateExtensionSettings: vi.fn(async (value) => value),
    getAutoTagSettings: vi.fn(async () => ({ enabled: true, semanticModelId: 'qwen' })),
    getAutoTagStatus: vi.fn(async () => ({ enabled: true, dependencies: { onnxruntime: true }, torch: {} })),
    getCurrentAutoTagJob: vi.fn(async () => null),
    getAutoTagModels: vi.fn(async () => ({ models: MODELS, downloadJob: null })),
    getYtdlpStatus: vi.fn(async () => ({ installed: true, version: '2026.01.01', updatePolicy: 'manual' })),
    getRuntimeStatus: vi.fn(async () => ({ app: { packaged: false, version: '4.1.0' } })),
    getAiRuntimeProfiles: vi.fn(async () => ({ profiles: [] })),
    getUpdateStatus: vi.fn(async () => ({ currentVersion: '4.1.0', settings: {} })),
    getAiModelDefaults: vi.fn(async () => ({ modelDefaults: {} })),
    getAutoTagRegistry: vi.fn(async () => AI_MODEL_REGISTRY),
    getDirectory: vi.fn(async () => ['alice']),
    getShares: vi.fn(async () => ({ sharedByMe: ['alice'], sharedWithMe: ['bob', 'gallery'], declinedByOthers: ['alice'], declinedByMe: [] })),
    setShareDeclined: vi.fn(async () => ({ sharedWithMe: ['gallery'], declinedByOthers: [], declinedByMe: ['bob'] })),
    getMe: vi.fn(async () => ({ username: 'neko', serverLibrary: { name: 'gallery' } })),
    getApiTokens: vi.fn(async () => [{ id: 1, label: 'Browser Extension', createdAt: '2026-01-02T00:00:00Z' }]),
    getAutoTagJobSuggestions: vi.fn(async () => [{ id: 1, postId: 5, status: 'suggested', suggestedTags: ['cat'], suggestedSafety: 'safe' }]),
    updateDataDir: vi.fn(async () => ({ needs_migration: true, old_path: '/srv/neko', new_path: '/mnt/neko' })),
  }
  const publishingApi = {
    getSwitch: vi.fn(async () => ({ enabled: false })),
    getInvitesSwitch: vi.fn(async () => ({ enabled: false })),
    getListSwitch: vi.fn(async () => ({ taking: false })),
    getListEntries: vi.fn(async () => []),
    getInvites: vi.fn(async () => ({ invites: [] })),
    getBooru: vi.fn(async () => null),
    previewBooru: vi.fn(async () => ({ posts: [], total: 0, page: 1, pages: 0 })),
    saveBooru: vi.fn(async (library, booru) => ({ ...booru, address: `/b/${booru.name}` })),
  }
  const publicBooruApi = { getBooru: vi.fn(async () => ({ posts: 128 })) }
  const imageCdnApi = {
    get: vi.fn(async () => ({ enabled: true, address: 'https://pics.example', linkHours: 72, cloudflareZone: 'z1', cloudflareTokenSet: true })),
    save: vi.fn(async ({ cloudflareToken, ...kept }) => ({ ...kept, cloudflareTokenSet: true })),
  }
  return { api, default: api, publishingApi, publicBooruApi, imageCdnApi }
})

import api, { imageCdnApi, publicBooruApi, publishingApi } from '../api'
import SettingsView from './SettingsView.vue'
import { useAuthStore } from '../account/auth.js'

const push = vi.fn()
const route = vi.hoisted(() => ({ hash: '' }))
vi.mock('vue-router', async (original) => ({ ...await original(), useRouter: () => ({ push }), useRoute: () => route }))

// What is shown can only be asked of a page: isVisible() is true for all that is in none.
enableAutoUnmount(afterEach)
async function mountSettings({ isAdmin = true, ...rest } = {}) {
  const pinia = createPinia()
  useAuthStore(pinia).user = { id: 1, username: 'neko', isAdmin, ...rest }
  const wrapper = mount(SettingsView, { attachTo: document.body, global: { plugins: [pinia], stubs: { RouterLink: true } } })
  await flushPromises()
  return wrapper
}

const setting = (wrapper, id) => wrapper.get(`[data-setting="${id}"]`)
const button = (wrapper, text) => wrapper.findAll('button').find((b) => b.text() === text)
const sectionTitles = (wrapper) => wrapper.findAll('.section-title').map((title) => title.text())

describe('SettingsView', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('asks before the page is left with unsaved changes, but not when signing out', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/settings', component: SettingsView }, { path: '/', component: { render: () => null } }],
    })
    await router.push('/settings')
    const pinia = createPinia()
    const auth = useAuthStore(pinia)
    auth.user = { id: 1, username: 'neko', isAdmin: true }
    const wrapper = mount(RouterView, { global: { plugins: [pinia, router], stubs: { RouterLink: true } } })
    await flushPromises()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    const closeTab = () => {
      const event = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(closeTab()).toBe(false)

    await setting(wrapper, 'extension-post-id').get('input').setValue(false)
    expect(wrapper.text()).toContain('Not saved yet')
    await router.push('/')
    expect(router.currentRoute.value.path).toBe('/settings')
    expect(confirm).toHaveBeenCalledWith('Some settings are not saved yet. Leave and lose the changes?')
    expect(closeTab()).toBe(true)

    auth.user = null
    await router.push('/')
    expect(router.currentRoute.value.path).toBe('/')
    expect(confirm).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('opens the section a link names', async () => {
    route.hash = '#booru-list'
    publishingApi.getListEntries.mockResolvedValueOnce([{ id: 1, address: 'https://lakes.example/b/lakes', title: 'Lakes', state: 'asked' }])
    const shown = []
    Element.prototype.scrollIntoView = function () { shown.push(this.id) }
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
    const wrapper = await mountSettings()
    route.hash = ''
    expect(shown).toEqual(['section-booru-list'])
    expect(setting(wrapper, 'booru-list-entries').isVisible()).toBe(true)
    expect(setting(wrapper, 'signed-in').isVisible()).toBe(false)
    wrapper.unmount()
    delete Element.prototype.scrollIntoView
    vi.unstubAllGlobals()
  })

  it('shows every section with its loaded content, one group at a time', async () => {
    const wrapper = await mountSettings()
    expect(sectionTitles(wrapper)).toEqual([
      'Account and sharing',
      'Access tokens',
      'Your data',
      'Publishing on this server',
      'Public booru of the server library',
      'Search box',
      'Smart search and booru sites',
      'Browser extension uploads',
      'Videos that need a login',
      'Video downloader (yt-dlp)',
      'AI features',
      'Tag your existing library',
      'Models',
      'What AI may tag',
      'Accuracy and limits',
      'Descriptions and context (Qwen)',
      'Where AI runs',
      'Models for each tagging style',
      'Who uses this server',
      'Server library',
      'Deleted posts',
      'Updates and restart',
      'Sign-up and terms',
      'Storage folder',
      'Network address',
      'Image CDN',
      'About this server',
    ])
    expect(setting(wrapper, 'api-tokens').text()).toContain('Browser Extension')
    expect(setting(wrapper, 'ytdlp-status').text()).toContain('Ready, version 2026.01.01')
    expect(setting(wrapper, 'ai-status').text()).toContain('1 of 2 models')
    expect(setting(wrapper, 'ai-model-list').text()).toContain('WD Tagger')
    expect(setting(wrapper, 'qwen-model').text()).toContain('Qwen2.5-VL')
    expect(setting(wrapper, 'ai-bulk').text()).toContain('Runs WD Tagger')
    expect(wrapper.findAll('.profile')).toHaveLength(3)
    expect(setting(wrapper, 'data-folder').get('input').element.value).toBe('/srv/neko')
    expect(wrapper.text()).toContain('http://127.0.0.1:8000')
    expect(setting(wrapper, 'about-folders').text()).toContain('/srv/neko/db.sqlite')
    expect(setting(wrapper, 'about-folders').text()).toContain('PostsIn object storage')
    expect(wrapper.find('.preview-modal').exists()).toBe(false)

    expect(setting(wrapper, 'port').element.closest('section[aria-labelledby]').style.display).toBe('none')
    await wrapper.findAll('.settings-nav button').find((b) => b.text().startsWith('Server')).trigger('click')
    expect(setting(wrapper, 'port').element.closest('section[aria-labelledby]').style.display).toBe('')
  })

  it('opens a public booru only with what was chosen, and not before its posts were shown', async () => {
    const wrapper = await mountSettings({ isAdmin: false, mayPublish: true })
    const ratings = setting(wrapper, 'booru-ratings').findAll('input')
    expect(ratings.map((box) => box.element.checked)).toEqual([false, false, false])
    expect(setting(wrapper, 'booru-tags').findAll('[type="radio"]').some((choice) => choice.element.checked)).toBe(false)
    const save = () => wrapper.findAll('.save-row button').find((b) => /open to everyone|public booru/.test(b.text()))

    vi.useFakeTimers()
    try {
      await setting(wrapper, 'booru-enabled').get('input').setValue(true)
      await setting(wrapper, 'booru-name').get('input').setValue('My-Lakes')
      await ratings[0].setValue(true)
      await setting(wrapper, 'booru-tags').get('[value="tags"]').setValue(true)
      expect(setting(wrapper, 'booru-preview').text()).toContain('Write at least one tag.')
      expect(save().element.disabled).toBe(true)
      await setting(wrapper, 'booru-tags').get('.tags').setValue('Public lake')
      expect(save().element.disabled).toBe(true)

      const seen = { id: 7, extension: '.png', tags: [], thumbUrl: '/t/7.jpg', fileUrl: '/f/7.png' }
      publishingApi.previewBooru.mockResolvedValueOnce({ posts: [seen], total: 128, page: 1, pages: 6 })
      await vi.advanceTimersByTimeAsync(1000)
    } finally {
      vi.useRealTimers()
    }
    const chosen = {
      name: 'my-lakes', ratings: ['safe'], requiredTags: ['public', 'lake'], excludedTags: [],
      everything: false, keepMetadata: false, showSources: false, searchEngines: false,
    }
    expect(publishingApi.previewBooru).toHaveBeenCalledWith('mine', expect.objectContaining(chosen), 1)
    expect(setting(wrapper, 'booru-preview').text()).toContain('128 posts')
    expect(setting(wrapper, 'booru-preview').findAll('img')).toHaveLength(1)
    expect(wrapper.get('.keep-in-mind').text()).toContain('Whatever a visitor saves stays with them.')

    expect(save().text()).toBe('Save and open to everyone')
    await save().trigger('click')
    await flushPromises()
    expect(publishingApi.saveBooru).toHaveBeenCalledWith('mine', expect.objectContaining({ ...chosen, enabled: true }))
    expect(wrapper.get('.copy-field input').element.value).toBe(`${window.location.origin}/b/my-lakes`)
  })

  it('says so when an open booru shows nothing any more, and lets it be saved again as it is', async () => {
    const kept = { name: 'lakes', enabled: true, ratings: ['safe'], everything: true, requiredTags: [], excludedTags: ['gone'], address: '/b/lakes' }
    publishingApi.getBooru.mockResolvedValueOnce(kept)
    publishingApi.previewBooru.mockResolvedValueOnce({ posts: [], total: 5, page: 1, pages: 1 })
    publicBooruApi.getBooru.mockResolvedValueOnce({ posts: 0 })
    const wrapper = await mountSettings({ isAdmin: false, mayPublish: true })
    expect(publicBooruApi.getBooru).toHaveBeenLastCalledWith('lakes')
    expect(wrapper.text()).toContain('Visitors see no posts now.')

    await vi.waitFor(() => expect(button(wrapper, 'Save public booru').element.disabled).toBe(false))
    await button(wrapper, 'Save public booru').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Visitors see 128 posts now.')
  })

  it('has no public booru for an account that may not publish', async () => {
    publishingApi.getBooru.mockClear()
    const wrapper = await mountSettings({ isAdmin: false, mayPublish: false })
    expect(wrapper.get('.settings-nav').text()).not.toContain('Public booru')
    expect(wrapper.find('[data-setting="booru-enabled"]').exists()).toBe(false)
    expect(publishingApi.getBooru).not.toHaveBeenCalled()
    expect(publishingApi.getInvites).not.toHaveBeenCalled()
  })

  it('says how long links outlive sharing, and sends the Cloudflare token only when one is typed', async () => {
    const wrapper = await mountSettings()
    expect(setting(wrapper, 'cdn-enabled').text()).toContain('links given out before still work for up to 3 days')
    const token = wrapper.get('#cdn-token')
    expect(token.element.value).toBe('')

    await setting(wrapper, 'cdn-link-hours').get('input').setValue(12)
    await button(wrapper, 'Save image CDN').trigger('click')
    await flushPromises()
    expect(imageCdnApi.save.mock.calls[0][0]).toEqual({ enabled: true, address: 'https://pics.example', linkHours: 12, cloudflareZone: 'z1' })
    await token.setValue('secret')
    await button(wrapper, 'Save image CDN').trigger('click')
    await flushPromises()
    expect(imageCdnApi.save.mock.calls[1][0].cloudflareToken).toBe('secret')
    expect(token.element.value).toBe('')
  })

  it('does not claim there are no other accounts when they could not be loaded', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.getDirectory.mockRejectedValueOnce(new Error('offline'))
    const wrapper = await mountSettings()
    expect(setting(wrapper, 'share-library').text()).toContain('Could not load this')
    expect(setting(wrapper, 'share-library').text()).not.toContain('no other accounts')
  })

  it('changes your own password, and says why when it is refused', async () => {
    api.getAuthStatus = vi.fn(async () => ({ hasUsers: true, minPasswordLength: 10 }))
    api.changePassword = vi.fn()
      .mockRejectedValueOnce(Object.assign(new Error('Too many attempts.'), { status: 429, retryAfterMs: 30000 }))
      .mockRejectedValueOnce(Object.assign(new Error('That is not your current password.'), { status: 403 }))
      .mockResolvedValue({ ok: true })
    const wrapper = await mountSettings({ isAdmin: false })
    const row = setting(wrapper, 'change-password')
    const change = async (current, next, again = next) => {
      for (const [id, value] of [['current', current], ['new', next], ['repeated', again]]) await row.get(`#${id}-password`).setValue(value)
      await row.get('form').trigger('submit')
      await flushPromises()
    }
    await change('old secret', 'too short')
    expect(row.text()).toContain('Use at least 10 characters.')
    await change('old secret', 'a longer one', 'a longer two')
    expect(row.text()).toContain('The two new passwords are not the same.')
    expect(api.changePassword).not.toHaveBeenCalled()

    await change('old secret', 'a longer one')
    expect(row.get('[role="alert"]').text()).toContain('Too many attempts. Try again in 30 seconds.')
    await change('wrong', 'a longer one')
    expect(row.get('[role="alert"]').text()).toContain('That is not your current password.')
    api.getApiTokens.mockResolvedValueOnce([])
    await change('old secret', 'a longer one')
    expect(api.changePassword).toHaveBeenLastCalledWith('old secret', 'a longer one')
    expect(row.get('[role="status"]').text()).toContain('Password changed. You are signed out everywhere else.')
    expect(row.get('#current-password').element.value).toBe('')
    // The tokens ended with the old password.
    expect(setting(wrapper, 'api-tokens').text()).not.toContain('Browser Extension')
  })

  it('leaves out what only an admin can change, but keeps tagging your own library', async () => {
    const { api } = await import('../api')
    api.updateAutoTagSettings = vi.fn()
    // The server refuses these to a regular account.
    for (const refused of ['getSettings', 'getYtdlpStatus', 'getAiRuntimeProfiles']) api[refused].mockRejectedValueOnce(new Error('Admin access required'))
    api.createAutoTagJob = vi.fn(async () => ({ id: 7, status: 'completed', dryRun: true, processed: 0, total: 0 }))
    const wrapper = await mountSettings({ isAdmin: false })
    expect(sectionTitles(wrapper)).toEqual([
      'Account and sharing',
      'Access tokens',
      'Your data',
      'Search box',
      'Tag your existing library',
      'About this server',
    ])
    expect(wrapper.findAll('.nav-title').map((title) => title.text())).toEqual(['All', 'Account', 'Search and tags', 'AI tagging', 'Server'])
    for (const adminOnly of ['Enable AI features', 'Hugging Face token', 'Tagging models', 'Save AI settings', 'Restart', 'Port', 'Folders in use']) {
      expect(wrapper.text()).not.toContain(adminOnly)
    }

    expect(wrapper.text()).not.toContain('Admin access required')

    await button(wrapper, 'Preview tags').trigger('click')
    await flushPromises()
    expect(api.createAutoTagJob).toHaveBeenCalled()
    expect(api.updateAutoTagSettings).not.toHaveBeenCalled()
  })

  it('keeps AI edits until they are saved, and a switch does not save them along', async () => {
    const { api } = await import('../api')
    api.updateAutoTagSettings = vi.fn(async (value) => value)
    const wrapper = await mountSettings()
    expect(button(wrapper, 'Save AI settings')).toBeUndefined()

    await setting(wrapper, 'ai-max-tags').get('input').setValue(12)
    await setting(wrapper, 'booru-suggest').get('input').setValue(true)
    await flushPromises()
    expect(api.updateAutoTagSettings.mock.lastCall[0]).toMatchObject({ booruSuggestEnabled: true })
    expect(api.updateAutoTagSettings.mock.lastCall[0].maxTags).not.toBe(12)

    await button(wrapper, 'Save AI settings').trigger('click')
    await flushPromises()
    expect(api.updateAutoTagSettings.mock.lastCall[0]).toMatchObject({ booruSuggestEnabled: true, maxTags: 12 })
    expect(button(wrapper, 'Save AI settings')).toBeUndefined()
  })

  it("restores the server's built-in Qwen instructions over a custom prompt", async () => {
    const { api } = await import('../api')
    api.getAutoTagSettings.mockResolvedValueOnce({ enabled: true, semanticModelId: 'qwen', semanticPrompt: 'My own prompt.' })
    api.updateAutoTagSettings = vi.fn(async (value) => value)
    const wrapper = await mountSettings()
    const prompt = setting(wrapper, 'qwen-prompt').get('textarea')
    expect(prompt.element.value).toBe('My own prompt.')

    await button(wrapper, 'Restore the built-in instructions').trigger('click')
    await flushPromises()
    expect(prompt.element.value).toBe(AI_MODEL_REGISTRY.defaultSemanticPrompt)
    await button(wrapper, 'Save AI settings').trigger('click')
    await flushPromises()
    expect(api.updateAutoTagSettings.mock.lastCall[0].semanticPrompt).toBe(AI_MODEL_REGISTRY.defaultSemanticPrompt)
  })

  const shownSettings = (wrapper) => wrapper.findAll('[data-setting]')
    .filter((row) => {
      for (let el = row.element; el; el = el.parentElement) if (el.style.display === 'none') return false
      return true
    })
    .map((row) => row.attributes('data-setting'))

  it('finds one setting by an everyday word, opens it, and goes back when cleared', async () => {
    const wrapper = await mountSettings()
    const before = shownSettings(wrapper)
    const search = wrapper.get('#settings-search')

    // The folder's section starts closed, in a group that is not on screen.
    await search.setValue('migrate')
    expect(shownSettings(wrapper)).toEqual(['data-folder'])
    expect(wrapper.get('[role="search"] [role="status"]').text()).toBe('1 setting matches')

    await search.setValue('zzzz')
    expect(shownSettings(wrapper)).toEqual([])
    expect(wrapper.text()).toContain('No setting matches “zzzz”')

    await search.trigger('keydown', { key: 'Escape' })
    expect(search.element.value).toBe('')
    expect(shownSettings(wrapper)).toEqual(before)
  })

  it('lists all settings it offers in one place, and opens the one that is chosen', async () => {
    api.getAutoTagSettings.mockResolvedValueOnce({ enabled: false })
    Element.prototype.scrollIntoView = vi.fn()
    const wrapper = await mountSettings()
    await wrapper.findAll('.settings-nav button')[0].trigger('click')
    const row = (title) => wrapper.findAll('.all-settings button').find((b) => b.get('.all-title').text() === title)
    expect(row('Auto-search while typing').text()).toContain('Show results as you type')
    expect(wrapper.findAll('.all-blocked')[0].text()).toContain('first.')
    expect(setting(wrapper, 'port').isVisible()).toBe(false)

    await row('Auto-search while typing').trigger('click')
    await flushPromises()
    expect(wrapper.find('.all-settings').exists()).toBe(false)
    expect(document.activeElement).toBe(setting(wrapper, 'search-while-typing').element)
    delete Element.prototype.scrollIntoView
    wrapper.unmount()

    const member = await mountSettings({ isAdmin: false })
    await member.findAll('.settings-nav button')[0].trigger('click')
    expect(member.get('.all-settings').text()).toContain('Auto-search while typing')
    expect(member.get('.all-settings').text()).not.toContain('Semantic search')
  })

  it('offers to update AI software that is older than this version asks for, and says how large that is', async () => {
    api.installAiRuntime = vi.fn(async () => ({ status: 'completed', message: 'The AI software is up to date.' }))
    api.getAiRuntimeProfiles.mockResolvedValueOnce({
      profiles: [{ id: 'cpu', label: 'Local CPU AI', downloadSize: '~3-5 GB' }], installed: { profile: 'cpu' }, outdated: true,
    })
    const row = setting(await mountSettings(), 'ai-runtime')
    expect(row.text()).toContain('Updating downloads ~3-5 GB')
    await button(row, 'Update AI software').trigger('click')
    await flushPromises()
    expect(api.installAiRuntime).toHaveBeenCalledWith('cpu')
    expect(row.text()).toContain('The AI software is up to date.')
    expect(button(row, 'Update AI software')).toBeUndefined()
  })

  it('points to the switch when the setting it finds is not on the page yet', async () => {
    const { api } = await import('../api')
    api.getAutoTagSettings.mockResolvedValueOnce({ enabled: false })
    const wrapper = await mountSettings()
    await wrapper.get('#settings-search').setValue('cuda device')
    expect(shownSettings(wrapper)).toEqual(['ai-enabled'])
    expect(setting(wrapper, 'ai-enabled').text()).toContain('Graphics card or processor')
  })

  it('neither shows nor finds what is frozen until somebody needs it', async () => {
    const wrapper = await mountSettings({ mayPublish: true })
    for (const [id, words] of [['booru-apply', 'another server’s list'], ['server-moved', 'new address'], ['booru-list-taking', 'let others apply'], ['booru-list-entries', 'the list others apply']]) {
      expect(wrapper.find(`[data-setting="${id}"]`).exists()).toBe(false)
      await wrapper.get('#settings-search').setValue(words)
      expect(shownSettings(wrapper), words).toEqual([])
    }
  })

  it('hides what is only for hosting other people until that is turned on', async () => {
    localStorage.setItem('nekobooru.settingsGroup', 'publishing')
    const me = { username: 'neko', isAdmin: true, mayPublish: true, mayInvite: true }
    api.getHosting.mockResolvedValueOnce({ forOthers: false, inUse: [] })
    api.setHosting = vi.fn(async (forOthers) => ({ forOthers, inUse: ['serverLibrary', 'terms'] }))
    api.getMe.mockResolvedValueOnce({ ...me, forOthers: true })
    api.getServerLibrary.mockClear()
    const wrapper = await mountSettings({ ...me, forOthers: false })
    const groups = () => wrapper.findAll('.nav-title').map((title) => title.text())
    expect(groups()).toEqual(['All', 'Account', 'Search and tags', 'Uploads', 'AI tagging', 'Server'])
    expect(setting(wrapper, 'signed-in').isVisible()).toBe(true) // the remembered group is not there
    expect(sectionTitles(wrapper)).not.toContain('Sign-up and terms')
    expect(wrapper.find('[data-setting="terms-read"]').exists()).toBe(false)
    expect(api.getServerLibrary).not.toHaveBeenCalled()
    await wrapper.get('#settings-search').setValue('terms')
    expect(shownSettings(wrapper)).toEqual(['for-others'])

    const row = setting(wrapper, 'for-others')
    await row.get('input').setValue(true)
    await flushPromises()
    expect(api.setHosting).toHaveBeenCalledWith(true)
    expect(groups()).toContain('Public booru')
    expect(sectionTitles(wrapper)).toContain('Sign-up and terms')
    expect(row.text()).toContain('In use now: a server library, terms of use.')

    api.setHosting.mockRejectedValueOnce(new Error('Turn these off first: a server library, terms.'))
    await row.get('input').setValue(false)
    await flushPromises()
    expect(row.text()).toContain('Turn these off first: a server library, terms.')
    expect(row.get('input').element.checked).toBe(true)
  })

  it('does not find admin-only settings for a regular account', async () => {
    const wrapper = await mountSettings({ isAdmin: false })
    for (const word of ['port', 'restart', 'cookies', 'gpu', 'gelbooru', 'hugging face', 'threshold']) {
      await wrapper.get('#settings-search').setValue(word)
      expect(shownSettings(wrapper), word).toEqual([])
      expect(wrapper.text()).toContain('No setting matches')
    }
  })

  it('shows your space, and lets you take your library along', async () => {
    const free = await mountSettings({ isAdmin: false })
    expect(setting(free, 'storage-used').text()).toContain('1.50 KB used. Your account has no limit.')
    expect(setting(free, 'export-library').get('a').attributes('href')).toBe('/api/account/export')
    api.getStorage.mockResolvedValueOnce({ used: 2048, limit: 2048 })
    const full = setting(await mountSettings({ isAdmin: false }), 'storage-used')
    expect(full.text()).toContain('2.00 KB of 2.00 KB used.')
    expect(full.text()).toContain('Your space is full')
    api.getStorage.mockRejectedValueOnce(new Error('offline'))
    expect(setting(await mountSettings(), 'storage-used').text()).toContain('Could not load this.')
  })

  it('says what uploads without a post take, and deletes them only after asking with the number', async () => {
    api.getLeftOverUploads.mockResolvedValueOnce({ count: 3, bytes: 4096 })
    api.deleteLeftOverUploads = vi.fn(async () => ({ count: 0, bytes: 0 }))
    const row = setting(await mountSettings({ isAdmin: false }), 'left-over-uploads')
    expect(row.text()).toContain('3 uploads take 4.00 KB.')
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await row.get('button').trigger('click')
    expect(ask.mock.calls[0][0]).toContain('Delete 3 uploads (4.00 KB)')
    expect(api.deleteLeftOverUploads).not.toHaveBeenCalled()
    await row.get('button').trigger('click')
    await flushPromises()
    expect(row.text()).toContain('You have 4.00 KB back.')
    expect(row.text()).toContain('There are none.')
  })

  it('says what your deleted posts take, and removes them for good only after asking with the number', async () => {
    api.getStorage.mockResolvedValueOnce({ used: 4096, limit: null, deleted: 2048 }).mockResolvedValueOnce({ used: 2048, limit: null, deleted: 0 })
    api.removeDeletedPosts = vi.fn(async () => ({ removed: 3, bytes: 2048 }))
    const row = setting(await mountSettings({ isAdmin: false }), 'own-deleted-posts')
    expect(row.text()).toContain('They take 2.00 KB.')
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await row.get('button').trigger('click')
    expect(ask.mock.calls[0][0]).toContain('Remove 2.00 KB of deleted posts for good?')
    expect(api.removeDeletedPosts).not.toHaveBeenCalled()
    await row.get('button').trigger('click')
    await flushPromises()
    expect(row.text()).toContain('Removed 3 deleted posts.')
    expect(row.text()).toContain('They take no space.')
  })

  it('lets an admin have deleted posts removed only after showing how many go now and from then on', async () => {
    api.previewDeletedPosts = vi.fn(async () => ({ posts: 12, bytes: 4096 }))
    api.setDeletedPosts = vi.fn(async (days) => ({ days }))
    const wrapper = await mountSettings()
    const row = setting(wrapper, 'deleted-posts-days')
    const save = button(wrapper, 'Save deleted posts')
    vi.useFakeTimers()
    try {
      await setting(wrapper, 'deleted-posts-removed').get('input').setValue(true)
      await row.get('input').setValue(14)
      expect(save.element.disabled).toBe(true)
      await vi.advanceTimersByTimeAsync(1000)
    } finally {
      vi.useRealTimers()
    }
    expect(api.previewDeletedPosts.mock.calls).toEqual([[14]])
    expect(row.text()).toContain('Now: 12 deleted posts would go, which frees 4.00 KB.')
    expect(row.text()).toContain('From then on: every deleted post, 14 days after it was deleted.')
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await save.trigger('click')
    expect(api.setDeletedPosts).not.toHaveBeenCalled()
    await save.trigger('click')
    await flushPromises()
    expect(ask.mock.calls[1][0]).toContain('This removes 12 deleted posts')
    expect(api.setDeletedPosts).toHaveBeenCalledWith(14)

    // Keeping them longer, or for good, takes nothing away.
    await setting(wrapper, 'deleted-posts-removed').get('input').setValue(false)
    await button(wrapper, 'Save deleted posts').trigger('click')
    await flushPromises()
    expect(ask).toHaveBeenCalledTimes(2)
    expect(api.setDeletedPosts).toHaveBeenLastCalledWith(null)
  })

  it('deletes your account only with your password, and says why it cannot go', async () => {
    const refusal = (code, message) => Object.assign(new Error(message), { status: 409, detail: { code } })
    api.deleteAccount = vi.fn()
      .mockRejectedValueOnce(refusal('wrong_password', 'That is not your password.'))
      .mockRejectedValueOnce(refusal('last_admin', 'last_admin'))
      .mockResolvedValue({ ok: true })
    const wrapper = await mountSettings()
    const row = setting(wrapper, 'delete-account')
    await row.get('button').trigger('click')
    expect(row.text()).toContain('What you added to the server library')
    expect(row.get('[type="submit"]').attributes('disabled')).toBeDefined()
    const tryWith = async (password) => {
      await row.get('#leave-password').setValue(password)
      await row.get('form').trigger('submit')
      await flushPromises()
    }
    await tryWith('wrong')
    expect(row.get('[role="alert"]').text()).toContain('That is not your password.')
    await tryWith('secret')
    expect(row.get('[role="alert"]').text()).toContain('You are the only admin here.')
    expect(push).not.toHaveBeenCalled()
    await tryWith('secret')
    expect(api.deleteAccount).toHaveBeenLastCalledWith('secret')
    expect(push).toHaveBeenCalledWith({ name: 'login' })
  })

  it('says how many posts become visible before a server library is chosen', async () => {
    let count
    api.previewServerLibrary = vi.fn(() => new Promise((resolve) => { count = resolve }))
    api.updateServerLibrary = vi.fn(async (choice) => choice)
    const wrapper = await mountSettings()
    api.getMe.mockImplementationOnce(async () => ({ id: 1, username: 'neko', isAdmin: true }))
    const row = setting(wrapper, 'server-library')
    const save = () => button(wrapper, 'Save server library')
    expect(row.findAll('option').map((option) => option.text())).toEqual(['None', 'neko', 'gallery'])
    expect(setting(wrapper, 'everyone-shares').get('input').attributes('disabled')).toBeDefined()

    await row.get('select').setValue('gallery')
    expect(save().attributes('disabled')).toBeDefined()
    count({ posts: 42 })
    await flushPromises()
    expect(row.text()).toContain("42 posts in gallery's library will become visible to every account.")
    await setting(wrapper, 'everyone-shares').get('input').setValue(true)
    await save().trigger('click')
    await flushPromises()
    expect(api.updateServerLibrary).toHaveBeenCalledWith({ name: 'gallery', everyoneShares: true, removeMetadata: true })
    expect(wrapper.text()).toContain("Saved. Everyone sees gallery's library.")

    // Without a library there is nowhere to share to.
    await row.get('select').setValue(null)
    expect(setting(wrapper, 'everyone-shares').get('input').element.checked).toBe(false)
  })

  it('lets somebody decline a library that is shared with them, and take that back', async () => {
    const wrapper = await mountSettings({ serverLibrary: { name: 'gallery' } })
    const shared = setting(wrapper, 'shared-with-me')
    expect(setting(wrapper, 'share-library').text()).toContain('alice (declined)')
    expect(shared.findAll('button')).toHaveLength(1) // everyone sees the server library
    await shared.get('button').trigger('click')
    await flushPromises()
    expect(api.setShareDeclined).toHaveBeenLastCalledWith('bob', true)
    expect(shared.text()).toContain('bob (declined)')
    await shared.get('button').trigger('click')
    expect(api.setShareDeclined).toHaveBeenLastCalledWith('bob', false)
  })

  it('lets somebody accept a library they are offered, and says who has not answered yet', async () => {
    api.getShares.mockResolvedValueOnce({ sharedByMe: ['alice'], waitingForOthers: ['alice'], sharedWithMe: [], offeredToMe: ['bob'], declinedByOthers: [], declinedByMe: [] })
    api.setShareDeclined.mockResolvedValueOnce({ sharedWithMe: ['bob'], offeredToMe: [], declinedByOthers: [], declinedByMe: [] })
    const wrapper = await mountSettings()
    expect(setting(wrapper, 'share-library').text()).toContain('alice (has not answered yet)')
    const shared = setting(wrapper, 'shared-with-me')
    expect(shared.text()).toContain('bob wants to share with you')
    await button(shared, 'Accept').trigger('click')
    await flushPromises()
    expect(api.setShareDeclined).toHaveBeenLastCalledWith('bob', false)
    expect(shared.findAll('button').map((one) => one.text())).toEqual(['Decline'])
  })

  it('says what to install when yt-dlp cannot run the JavaScript of YouTube', async () => {
    const states = [
      [{ runtime: null, tooOld: null, part: true }, /nothing that can run it was found\. Install Deno/],
      [{ runtime: null, tooOld: { name: 'Node.js', version: '20.17.0' }, part: true }, /Node\.js 20\.17\.0 is too old.*Node\.js 22 or newer/],
      [{ runtime: { name: 'Deno', version: '2.9.8' }, tooOld: null, part: false }, /"Install latest version" adds it/],
      [{ runtime: { name: 'Deno', version: '2.9.8' }, tooOld: null, part: true }, /Ready for YouTube, with Deno 2\.9\.8/],
    ]
    for (const [javascript, text] of states) {
      api.getYtdlpStatus.mockResolvedValueOnce({ installed: true, version: '2026.01.01', updatePolicy: 'manual', javascript })
      const wrapper = await mountSettings()
      expect(setting(wrapper, 'ytdlp-status').text()).toMatch(text)
      wrapper.unmount()
    }
  })

  it('offers no bulk tagging to an account that may not use AI, and says why', async () => {
    const wrapper = await mountSettings({ isAdmin: false, may: { useAi: false } })
    expect(wrapper.find('[data-setting="ai-bulk"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('AI tagging is not switched on for your account.')
  })

  it('shows the admin what failed in the background', async () => {
    const failure = { what: 'Uploads', message: '3 failed in the last 7 days.', at: '2026-12-22T10:00:00', count: 3 }
    api.getRuntimeStatus.mockResolvedValueOnce({ backgroundFailures: [failure] })
    expect(setting(await mountSettings(), 'background-failures').text()).toContain('3 failed in the last 7 days.')
    api.getRuntimeStatus.mockResolvedValueOnce({ backgroundFailures: [] })
    expect(setting(await mountSettings(), 'background-failures').text()).toContain('Nothing failed')
  })

  it('shows the admin how full the disk is, and what to do once it is nearly full', async () => {
    const GB = 1024 ** 3
    const disk = { freeBytes: 3 * GB, totalBytes: 500 * GB, minFreeBytes: GB, warning: null }
    api.getRuntimeStatus.mockResolvedValueOnce({ disk })
    const roomy = setting(await mountSettings(), 'disk-room')
    expect(roomy.text()).toContain('3.00 GB of 500.0 GB are free.')
    expect(roomy.text()).not.toContain('bigger disk')
    api.getRuntimeStatus.mockResolvedValueOnce({ disk: { ...disk, warning: 'The disk is nearly full.' } })
    expect(setting(await mountSettings(), 'disk-room').text()).toMatch(/The disk is nearly full. Give the server a bigger disk/)
  })

  it('offers no update, restart, install or folder change on a server run by a container', async () => {
    // The server refuses these there.
    for (const refused of ['getUpdateStatus', 'getYtdlpStatus', 'getAiRuntimeProfiles']) api[refused].mockClear()
    const wrapper = await mountSettings({ managed: true })
    const ids = wrapper.findAll('[data-setting]').map((row) => row.attributes('data-setting'))
    for (const gone of ['update-check', 'restart', 'data-folder', 'host', 'port', 'ai-runtime', 'ytdlp-status']) expect(ids).not.toContain(gone)
    expect(ids).toEqual(expect.arrayContaining(['ai-status', 'cookies', 'about-status']))
    for (const refused of ['getUpdateStatus', 'getYtdlpStatus', 'getAiRuntimeProfiles']) expect(api[refused]).not.toHaveBeenCalled()

    for (const word of ['reboot', 'move data folder', 'upgrade', 'port']) {
      await wrapper.get('#settings-search').setValue(word)
      expect(shownSettings(wrapper), word).toEqual(['managed-server'])
    }
    expect(setting(wrapper, 'managed-server').text()).toContain('updated and restarted by whoever runs it, who also sets its network address')
  })

  it('says while a restart goes on that NekoBooru can still be used, and what came of it', async () => {
    api.getRuntimeStatus.mockResolvedValueOnce({ app: { version: '4.1.0' }, restart: { available: true, message: '' } })
    api.restartApp = vi.fn(async () => ({ instance: 'old' }))
    let restarting = true
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ status: 'ok', instance: 'old', restarting }) })))
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const wrapper = await mountSettings()
    await button(wrapper, 'Restart NekoBooru').trigger('click')
    await vi.waitFor(() => expect(setting(wrapper, 'restart').get('[role=status]').text()).toContain('You can keep using it'))
    restarting = false
    await vi.waitFor(() => expect(setting(wrapper, 'restart').get('[role=alert]').text()).toContain('it goes on without a restart'))
    vi.unstubAllGlobals()
  })

  it('offers a text for the terms, and shows them only once it says who to ask', async () => {
    api.getAuthStatus = vi.fn(async () => ({ hasUsers: true, hasTerms: true }))
    api.getAdminTerms = vi.fn(async () => ({ enabled: false, text: '' }))
    api.updateAdminTerms = vi.fn(async (terms) => terms)
    const wrapper = await mountSettings()
    await button(wrapper, 'Start from an example').trigger('click')
    await setting(wrapper, 'terms-enabled').get('input').setValue(true)
    const text = setting(wrapper, 'terms-text').get('textarea')
    expect(text.element.value).toContain('may also be published on the internet')
    expect(button(wrapper, 'Save terms').attributes('disabled')).toBeDefined()

    await text.setValue(text.element.value.replace(/\[your name.*?\]/, 'Neko, neko@example.org'))
    await button(wrapper, 'Save terms').trigger('click')
    await flushPromises()
    expect(api.updateAdminTerms.mock.lastCall[0]).toMatchObject({ enabled: true, text: expect.stringContaining('Ask Neko, neko@example.org.') })
    expect(wrapper.text()).toContain('Saved. Everyone can read the terms now.')
    expect(setting(wrapper, 'terms-read').text()).not.toContain('has none')
  })

  it('does not let terms it could not load be saved over', async () => {
    api.getAdminTerms = vi.fn(async () => { throw new Error('offline') })
    const wrapper = await mountSettings()
    expect(wrapper.text()).toContain('Could not load the terms.')
    expect(setting(wrapper, 'terms-text').get('textarea').attributes('disabled')).toBeDefined()
    expect(button(wrapper, 'Save terms').attributes('disabled')).toBeDefined()
  })

  it('saves the browser extension defaults', async () => {
    const { api } = await import('../api')
    const wrapper = await mountSettings()
    await button(wrapper, 'Save extension defaults').trigger('click')
    await flushPromises()
    expect(api.updateExtensionSettings).toHaveBeenCalledWith({
      saveTweetTag: true,
      saveTweetUsername: false,
      saveSourcePageUrl: true,
      saveMediaUrl: false,
      saveSemanticAnalysis: false,
    })
    expect(wrapper.text()).toContain('Extension defaults saved.')
  })

  it('opens the preview suggestions dialog once', async () => {
    const { api } = await import('../api')
    api.getCurrentAutoTagJob.mockResolvedValueOnce({ id: 4, status: 'completed', dryRun: true, processed: 1, total: 1 })
    const wrapper = await mountSettings()
    await button(wrapper, 'Review suggestions').trigger('click')
    await flushPromises()
    expect(api.getAutoTagJobSuggestions).toHaveBeenCalledWith(4, { page: 1, limit: 100 })
    expect(wrapper.findAll('.preview-modal')).toHaveLength(1)
    expect(wrapper.get('.preview-modal').text()).toContain('Post #5')
  })

  it('hides the migration prompt on Cancel', async () => {
    const wrapper = await mountSettings()
    const folder = setting(wrapper, 'data-folder')
    await folder.get('input').setValue('/mnt/neko')
    await button(folder, 'Change folder').trigger('click')
    await flushPromises()
    expect(folder.get('[role="alert"]').text()).toContain('/mnt/neko')

    await button(folder, 'Cancel').trigger('click')
    expect(folder.find('[role="alert"]').exists()).toBe(false)
    expect(folder.get('input').element.value).toBe('/srv/neko')
  })
})
