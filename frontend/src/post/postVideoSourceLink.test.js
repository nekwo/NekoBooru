// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import PostInfoSection from './PostInfoSection.vue'
import { videoSourceLinkFromPost } from './usePostPageFormat.js'

describe('video source link', () => {
  it('names the video site a post came from', () => {
    expect(videoSourceLinkFromPost({ source: 'https://www.youtube.com/watch?v=BdGpTc_VzJw' })).toEqual({
      url: 'https://www.youtube.com/watch?v=BdGpTc_VzJw',
      label: 'YouTube',
    })
    expect(videoSourceLinkFromPost({ source: 'https://old.reddit.com/r/videos/comments/abc/' })?.label).toBe('Reddit')
    expect(videoSourceLinkFromPost({ source: 'https://danbooru.donmai.us/posts/1' })).toBeNull()
    expect(videoSourceLinkFromPost({ source: '' })).toBeNull()
  })

  it('makes no link of a source that is a script', () => {
    const wrapper = mount(PostInfoSection, {
      props: { post: { id: 7, width: 1, height: 1, source: 'javascript://danbooru.donmai.us/%0aalert(1)' } },
      global: { plugins: [createPinia()] },
    })
    expect(wrapper.findAll('a').map((link) => link.attributes('href'))).toEqual([])
  })

  it('shows an Open on YouTube chip on the post', () => {
    const wrapper = mount(PostInfoSection, {
      props: { post: { id: 7, width: 2560, height: 1440, source: 'https://www.youtube.com/watch?v=BdGpTc_VzJw' } },
      global: { plugins: [createPinia()] },
    })
    const chip = wrapper.get('a[title="Open on YouTube"]')
    expect(chip.attributes('href')).toBe('https://www.youtube.com/watch?v=BdGpTc_VzJw')
    expect(chip.text()).toContain('YouTube')
  })
})
