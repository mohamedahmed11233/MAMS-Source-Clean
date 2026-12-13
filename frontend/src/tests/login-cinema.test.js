import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import LoginCinema from '../components/LoginCinema.vue'
import LoginMediaEditor from '../components/LoginMediaEditor.vue'
import track from '../assets/login-scenes/track.svg'
import { api } from '../services/api'
vi.mock('../services/api',()=>({api:{get:vi.fn(),post:vi.fn(),put:vi.fn(),delete:vi.fn()}}))
let wrapper
let onIntersection
beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal('matchMedia', () => ({matches:false, addEventListener:vi.fn(), removeEventListener:vi.fn()}))
  vi.stubGlobal('IntersectionObserver', class {
    constructor(callback) { onIntersection = callback }
    observe() {}
    unobserve() {}
    disconnect() {}
  })
})
afterEach(() => { wrapper?.unmount(); vi.unstubAllGlobals() })
const items = [
  {id:'one', media_type:'image', src:'/api/login-media/one/content/'},
  {id:'two', media_type:'video', src:'/api/login-media/two/content/'},
]

it('puts uploaded artwork in the moving tiles and loads a video when its tile enters view', async () => {
  api.get.mockResolvedValue({data:{items}})
  wrapper = mount(LoginCinema)
  await flushPromises()
  expect(wrapper.findAll('.login-film-column')).toHaveLength(6)
  expect(wrapper.find(`img[src="${items[0].src}"]`).exists()).toBe(true)
  const tile = wrapper.get('[data-tile="1-2"]')
  expect(wrapper.find('video').exists()).toBe(false)
  onIntersection([{target:tile.element,isIntersecting:true}])
  await flushPromises()
  expect(tile.get('video').attributes('src')).toBe(items[1].src)
  expect(tile.get('video').attributes('autoplay')).toBeDefined()
  onIntersection([{target:tile.element,isIntersecting:false}])
  await flushPromises()
  expect(tile.find('video').exists()).toBe(false)
})

it('uses the reference illustrations when the media API is unavailable', async () => {
  api.get.mockRejectedValue(new Error('offline'))
  wrapper = mount(LoginCinema)
  await flushPromises()
  expect(wrapper.get('.login-film-tile img').attributes('src')).toBe(track)
  expect(wrapper.find('video').exists()).toBe(false)
})
it('uploads dedicated artwork and persists its order independently',async()=>{
 api.get.mockResolvedValue({data:{items:[],formats:['.png'],max_bytes:1000,max_files:12}})
 api.post.mockResolvedValue({data:{items:[{...items[0],name:'image.png'}]}})
 wrapper=mount(LoginMediaEditor,{global:{stubs:{RouterLink:true}}});await flushPromises()
 const input=wrapper.get('input[type="file"]');Object.defineProperty(input.element,'files',{value:[new File(['image'],'image.png',{type:'image/png'})]})
 await input.trigger('change');await flushPromises();expect(api.post.mock.calls[0][0]).toBe('admin/login-media/')
 expect(wrapper.text()).toContain('image.png');expect(wrapper.text()).toContain('قبل تسجيل الدخول')
 api.delete.mockResolvedValue({});await wrapper.findAll('button').find(x=>x.text()==='إيقاف العرض').trigger('click');await flushPromises()
 expect(api.delete).toHaveBeenCalledWith('admin/login-media/one/')
 expect(wrapper.text()).toContain('لم تُضف وسائط')
})
