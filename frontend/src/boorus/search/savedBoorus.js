import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { api } from '../../api'
import { setAddedSites } from '../sites'
import { RATINGS_STORAGE_KEY, SOURCES_STORAGE_KEY } from './remoteSources.js'

// The NekoBoorus this account saved, as GET /api/boorus lists them. The list belongs
// to the account and is kept nowhere else; each of them is a source like the built-in
// boorus, under its `source` ('nb7').
const SAVED_SOURCE = /\bnb\d+\b/
const POSTS_PER_PAGE = 42
const MOST_PER_PAGE = 100

function siteOf(booru, all) {
  const name = booru.title || booru.name || booru.host
  const sameName = all.filter((other) => (other.title || other.name || other.host) === name).length > 1
  return {
    id: booru.source,
    label: sameName ? `${name} (${booru.host})` : name,
    transport: 'relay',
    homepage: booru.address,
    referer: '',
    defaultLimit: POSTS_PER_PAGE,
    maxLimit: MOST_PER_PAGE,
    // { id, address, host, private, state, ... }: only saved boorus have this.
    saved: booru,
  }
}

function keptTicks() {
  try {
    return `${localStorage.getItem(SOURCES_STORAGE_KEY)} ${localStorage.getItem(RATINGS_STORAGE_KEY)}`
  } catch {
    return ''
  }
}

export const useSavedBoorusStore = defineStore('savedBoorus', () => {
  const boorus = shallowRef([])
  const state = ref('loading') // 'loading', 'ready' or 'failed'
  let asked = null

  function adopt(list) {
    boorus.value = [...list].sort((a, b) => a.order - b.order)
    setAddedSites(boorus.value.map((booru) => siteOf(booru, boorus.value)))
    state.value = 'ready'
  }

  function load() {
    const now = Promise.resolve()
      .then(() => api.getSavedBoorus())
      .then((answer) => { if (asked === now) adopt(answer?.boorus || []) })
      .catch(() => { if (asked === now) state.value = 'failed' })
    asked = now
    return now
  }

  // Before a screen opens. A tick, a rating or an address that names a saved booru
  // would be dropped while nobody knows it, so only then does the screen wait.
  async function beforeScreen(address) {
    const first = asked || load()
    if (state.value === 'loading' && SAVED_SOURCE.test(`${address} ${keptTicks()}`)) await first
  }

  // Someone else may sign in next.
  function forget() {
    asked = null
    boorus.value = []
    setAddedSites([])
    state.value = 'loading'
  }

  return { boorus, state, adopt, load, beforeScreen, forget }
})
