// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PostCard from './PostCard.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const POST = { id: 7, filename: 'a.png', extension: '.png', width: 800, height: 400, thumbUrl: '/thumb/7.jpg', contentUrl: '/full/7.png' }
const preview = () => document.querySelector('.thumb-preview')
const sources = () => [...preview().querySelectorAll('img')].map((img) => img.getAttribute('src'))
let wrapper

async function hover(post = POST, pointerType = 'mouse') {
  wrapper = mount(PostCard, { props: { post }, global: { plugins: [createPinia()] } })
  const zone = wrapper.get('.preview-zone')
  // jsdom has no PointerEvent, so set the fields on a plain mouse event.
  const event = new MouseEvent('pointerenter', { clientX: 500, clientY: 600 })
  Object.defineProperty(event, 'pointerType', { value: pointerType })
  zone.element.dispatchEvent(event)
  vi.advanceTimersByTime(200)
  await wrapper.vm.$nextTick()
  return zone
}

describe('ThumbPreview on a card', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('shows the post enlarged while the corner is hovered', async () => {
    const zone = await hover()
    expect(sources()).toEqual(['/thumb/7.jpg', '/full/7.png'])
    expect(preview().style.width).toBe('560px')
    expect(preview().style.height).toBe('280px')
    await zone.trigger('pointerleave')
    expect(preview()).toBeNull()
  })

  it('enlarges only the thumbnail of a video', async () => {
    await hover({ ...POST, extension: '.mp4' })
    expect(sources()).toEqual(['/thumb/7.jpg'])
  })

  it('ignores touch, and goes away with its card', async () => {
    await hover(POST, 'touch')
    expect(preview()).toBeNull()
    wrapper.unmount()
    await hover()
    wrapper.unmount()
    expect(preview()).toBeNull()
  })
})
