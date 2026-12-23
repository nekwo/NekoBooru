// @vitest-environment jsdom
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const fakeRouter = vi.hoisted(() => {
  const router = {
    currentRoute: { value: { name: 'home', query: {} } },
    replace: null,
  }
  return router
})

import { isRemoteKey, setAddedSites } from '../sites'
import { LAYOUT_STORAGE_KEY, RATINGS_STORAGE_KEY, SOURCES_STORAGE_KEY, mirrorSourcesInto, useRemoteSourcesStore } from './remoteSources.js'

function freshStore(query = {}) {
  mirrorSourcesInto(fakeRouter)
  fakeRouter.currentRoute.value = { name: 'home', query }
  setActivePinia(createPinia())
  return useRemoteSourcesStore()
}

describe('useRemoteSourcesStore', () => {
  beforeEach(() => {
    localStorage.clear()
    fakeRouter.replace = vi.fn(async ({ query }) => {
      fakeRouter.currentRoute.value = { ...fakeRouter.currentRoute.value, query }
    })
  })

  it('keeps ticks in display order and never unticks the last source', () => {
    const store = freshStore()
    expect(store.toggle('sankaku')).toBe(true)
    expect(store.toggle('danbooru')).toBe(true)
    expect(store.sources).toEqual(['nekobooru', 'danbooru', 'sankaku'])
    expect(store.remoteSites).toEqual(['danbooru', 'sankaku'])
    expect(store.toggle('nekobooru')).toBe(true)
    expect(store.toggle('danbooru')).toBe(true)
    expect(store.sources).toEqual(['sankaku'])
    expect(store.toggle('sankaku')).toBe(false)
    expect(store.sources).toEqual(['sankaku'])
    expect(store.toggle('pixiv')).toBe(false)
  })

  it('writes every change to localStorage and replaces the route query', async () => {
    const store = freshStore({ q: 'cat', page: '2' })
    store.toggle('danbooru')
    store.setLayout('interleaved')
    await Promise.resolve()
    expect(JSON.parse(localStorage.getItem(SOURCES_STORAGE_KEY))).toEqual(['nekobooru', 'danbooru'])
    expect(localStorage.getItem(LAYOUT_STORAGE_KEY)).toBe('interleaved')
    expect(fakeRouter.replace).toHaveBeenLastCalledWith({ query: { q: 'cat', page: '2', sources: 'nekobooru,danbooru', layout: 'interleaved' } })
    expect(store.toRouteQuery()).toEqual({ sources: 'nekobooru,danbooru', layout: 'interleaved' })

    store.toggle('danbooru')
    store.setLayout('grouped')
    expect(fakeRouter.currentRoute.value.query).toEqual({ q: 'cat', page: '2' })
    expect(store.setLayout('mosaic')).toBe(false)
  })

  it('leaves the query of any route but home alone', async () => {
    const store = freshStore()
    fakeRouter.currentRoute.value = { name: 'settings', query: { tab: 'ai' } }
    expect(store.toggle('danbooru')).toBe(true)
    store.setLayout('interleaved')
    await Promise.resolve()
    expect(fakeRouter.replace).not.toHaveBeenCalled()
    expect(fakeRouter.currentRoute.value.query).toEqual({ tab: 'ai' })
    // The choice is still kept for when the home view next reads it.
    expect(JSON.parse(localStorage.getItem(SOURCES_STORAGE_KEY))).toEqual(['nekobooru', 'danbooru'])
  })

  it('restores from localStorage when the URL says nothing', () => {
    localStorage.setItem(SOURCES_STORAGE_KEY, JSON.stringify(['e621', 'nope', 'nekobooru']))
    localStorage.setItem(LAYOUT_STORAGE_KEY, 'interleaved')
    const store = freshStore()
    expect(store.sources).toEqual(['nekobooru', 'e621'])
    expect(store.layout).toBe('interleaved')
    store.fromRoute({ q: 'cat' })
    expect(store.sources).toEqual(['nekobooru', 'e621'])
    // The URL is brought in line so the view can be shared.
    expect(fakeRouter.replace).toHaveBeenCalledWith({ query: { sources: 'nekobooru,e621', layout: 'interleaved' } })
  })

  it('shows what the URL says, dropping invalid ids, and keeps only what is ticked', () => {
    localStorage.setItem(SOURCES_STORAGE_KEY, JSON.stringify(['nekobooru', 'e621']))
    const store = freshStore()
    fakeRouter.currentRoute.value = { name: 'home', query: { sources: 'gelbooru,bogus,danbooru', layout: 'interleaved' } }
    store.fromRoute(fakeRouter.currentRoute.value.query)
    expect(store.sources).toEqual(['danbooru', 'gelbooru'])
    expect(store.layout).toBe('interleaved')
    // The URL already matches apart from order; it is normalised once.
    expect(fakeRouter.replace).toHaveBeenCalledWith({ query: { sources: 'danbooru,gelbooru', layout: 'interleaved' } })

    expect(store.toggle('sankaku')).toBe(true)
    expect(store.sources).toEqual(['danbooru', 'sankaku', 'gelbooru'])
    expect(JSON.parse(localStorage.getItem(SOURCES_STORAGE_KEY))).toEqual(['nekobooru', 'e621', 'sankaku'])
    expect(localStorage.getItem(LAYOUT_STORAGE_KEY)).toBeNull()

    store.fromRoute({ sources: ['sankaku', 'nekobooru'], layout: 'grouped' })
    expect(store.sources).toEqual(['nekobooru', 'sankaku'])
    store.fromRoute({ sources: 'bogus' })
    expect(store.sources).toEqual(['nekobooru', 'e621', 'sankaku'])
    expect(store.layout).toBe('grouped')
  })

  it('knows a booru added while the app runs like the built-in ones', () => {
    localStorage.setItem(SOURCES_STORAGE_KEY, JSON.stringify(['cats', 'e621']))
    try {
      setAddedSites([{ id: 'cats', label: 'Cats', defaultLimit: 40, maxLimit: 100 }])
      const store = freshStore()
      expect(store.sources).toEqual(['e621', 'cats'])
      expect(store.toggleRating('cats', 'unsafe')).toBe(true)
      expect(store.toRouteQuery()).toMatchObject({ sources: 'e621,cats', ratings: 'cats:sq' })
      expect(isRemoteKey('cats:12')).toBe(true)
    } finally {
      setAddedSites([])
    }
    const without = freshStore()
    expect(without.sources).toEqual(['e621'])
    expect(isRemoteKey('cats:12')).toBe(false)
  })

  it('works without localStorage', () => {
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('blocked') })
    try {
      const store = freshStore()
      expect(store.sources).toEqual(['nekobooru'])
      expect(store.toggle('danbooru')).toBe(true)
      expect(store.sources).toEqual(['nekobooru', 'danbooru'])
    } finally {
      getItem.mockRestore()
      setItem.mockRestore()
    }
  })

  it('keeps per-site ratings, all on by default, and never switches off the last one', () => {
    const store = freshStore()
    expect(store.siteRatings('e621')).toEqual({ safe: true, sketchy: true, unsafe: true })
    expect(store.toRouteQuery().ratings).toBeUndefined()
    expect(store.toggleRating('e621', 'unsafe')).toBe(true)
    expect(store.siteRatings('e621')).toEqual({ safe: true, sketchy: true, unsafe: false })
    expect(store.siteRatings('danbooru')).toEqual({ safe: true, sketchy: true, unsafe: true })
    expect(JSON.parse(localStorage.getItem(RATINGS_STORAGE_KEY)).e621).toEqual({ safe: true, sketchy: true, unsafe: false })
    expect(store.toggleRating('nekobooru', 'safe')).toBe(false)
    store.toggleRating('danbooru', 'sketchy')
    store.toggleRating('danbooru', 'unsafe')
    expect(store.toggleRating('danbooru', 'safe')).toBe(false)
    expect(store.toRouteQuery().ratings).toBe('danbooru:s,e621:sq')
  })

  it('round-trips the ratings through the URL, which counts for its view only', async () => {
    const store = freshStore({ ratings: 'e621:sq,danbooru:s,bogus:x' })
    await store.fromRoute({ ratings: 'e621:sq,danbooru:s,bogus:x' })
    expect(store.siteRatings('e621')).toEqual({ safe: true, sketchy: true, unsafe: false })
    expect(store.siteRatings('danbooru')).toEqual({ safe: true, sketchy: false, unsafe: false })
    expect(store.siteRatings('sankaku')).toEqual({ safe: true, sketchy: true, unsafe: true })
    expect(fakeRouter.currentRoute.value.query.ratings).toBe('danbooru:s,e621:sq')

    // Only what is switched here is kept: a plain "/" shows it again, in the URL too.
    store.toggleRating('danbooru', 'sketchy')
    expect(fakeRouter.currentRoute.value.query.ratings).toBe('danbooru:sq,e621:sq')
    const reloaded = freshStore({})
    await reloaded.fromRoute({})
    expect(reloaded.siteRatings('e621').unsafe).toBe(true)
    expect(fakeRouter.currentRoute.value.query.ratings).toBe('danbooru:sq')

    // Turning everything back on drops the parameter.
    await reloaded.toggleRating('danbooru', 'unsafe')
    expect(fakeRouter.currentRoute.value.query).not.toHaveProperty('ratings')
  })
})
