// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { expect, it, vi } from 'vitest'
import PostGrid from './PostGrid.vue'

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))

const show = (posts) => mount(PostGrid, { props: { posts }, global: { plugins: [createPinia()] } })
const post = (id, thumbUrl) => ({ id, filename: `${id}.png`, extension: '.png', width: 4, height: 3, thumbUrl, contentUrl: thumbUrl })

it('asks once for new links when those to the CDN have run out', async () => {
  const wrapper = show([post(1, 'https://pics.example/old/1.jpg'), post(2, 'https://pics.example/old/2.jpg')])
  for (const picture of wrapper.findAll('.thumb-container img')) await picture.trigger('error')
  expect(wrapper.emitted('retry')).toHaveLength(1)

  // A picture this server itself does not have is no reason to.
  const own = show([post(1, '/api/media/thumbs/ab/1.jpg')])
  await own.get('.thumb-container img').trigger('error')
  expect(own.emitted('retry')).toBeUndefined()
})
