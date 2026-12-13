import { beforeEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import { routes, authGuard } from '../router'
import SecurityView from '../views/SecurityView.vue'
import AssetPicker from '../components/AssetPicker.vue'
import MediaUpload from '../components/MediaUpload.vue'
import AssetDetailView from '../views/AssetDetailView.vue'
vi.mock('../services/api', async importOriginal => ({ ...await importOriginal(), api:{ get:vi.fn(), post:vi.fn(), patch:vi.fn(), delete:vi.fn() }, setCsrfToken:vi.fn() }))
let pinia
const storage = { used_percent:90, free_bytes:1024**3, threshold_percent:85, backup_configured:false, alerts:[{ id:1,kind:'capacity' }] }
const listing = results => ({ data:{ results, next:null, previous:null, count:results.length } })
beforeEach(() => { vi.resetAllMocks(); pinia=createPinia(); setActivePinia(pinia); useAuthStore().user={ role:'administrator' }; useAuthStore().hydrated=true; api.get.mockImplementation(url => Promise.resolve(url==='security/storage/' ? { data:storage } : listing([]))) })
async function render(component=SecurityView, path='/security?tab=storage', props={}) {
  const router=createRouter({ history:createMemoryHistory(), routes }); await router.push(path)
  const wrapper=mount(component, { props, global:{ plugins:[pinia,router] } }); await flushPromises()
  return { wrapper, router }
}
async function tab(wrapper, name) { await wrapper.findAll('nav[aria-label="أقسام الإدارة"] a').find(link => link.get('span:last-child').text() === name).trigger('click'); await flushPromises() }
it('shows real capacity and unconfigured backup status without paths', async () => {
  const { wrapper }=await render(); expect(wrapper.text()).toContain('90٪'); expect(wrapper.text()).toContain('مسار النسخ الاحتياطي غير مضبوط'); expect(wrapper.text()).toContain('اقترب التخزين')
  wrapper.unmount()
})
it('restores the selected recycled item through the real endpoint', async () => {
  api.get.mockImplementation(url => Promise.resolve(url==='security/recycle/' ? listing([{ id:2,label:'old.jpg' }]) : { data:storage })); api.post.mockResolvedValue({ data:{ restored:true } })
  const { wrapper }=await render(); await tab(wrapper,'سلة المحذوفات'); expect(wrapper.text()).toContain('old.jpg')
  await wrapper.findAll('button').find(button => button.text()==='استعادة').trigger('click'); await flushPromises()
  await wrapper.findAll('button').find(button => button.text()==='تأكيد الاستعادة').trigger('click'); await flushPromises()
  expect(api.post).toHaveBeenCalledWith('security/recycle/2/restore/', {}); wrapper.unmount()
})
it('queries audit filters and safely displays audit text', async () => {
  api.get.mockImplementation(url => Promise.resolve(url==='security/audit/' ? listing([{ id:1, action:'record_updated', resource:'assets.asset', actor_username:'admin' }]) : { data:storage }))
  const { wrapper }=await render(); await tab(wrapper,'سجل النشاطات'); await wrapper.get('form select').setValue('assets.asset'); await wrapper.get('form').trigger('submit'); await flushPromises()
  expect(api.get.mock.calls.at(-1)[1].params.resource).toBe('assets.asset'); expect(wrapper.text()).toContain('record_updated'); wrapper.unmount()
})
it('reports queue failure without pretending a backup succeeded', async () => {
  api.post.mockRejectedValue({ response:{ status:503 } }); const { wrapper }=await render(); await tab(wrapper,'النسخ الاحتياطي')
  await wrapper.findAll('button').find(button => button.text()==='طلب نسخة احتياطية').trigger('click'); await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('غير متاح'); wrapper.unmount()
})
it('writes explicit per-object capabilities and preserves view-only defaults', async () => {
  api.get.mockImplementation(url => Promise.resolve(url==='users/' ? listing([{ id:3,username:'editor' }]) : url==='security/permissions/' ? { data:{restricted:true,grants:[]} } : { data:storage })); api.post.mockResolvedValue({ data:{ updated:true } })
  const { wrapper }=await render(); await tab(wrapper,'صلاحيات العناصر')
  wrapper.findComponent(AssetPicker).vm.$emit('update:modelValue', [{ id:44,original_filename:'asset.jpg' }]); await flushPromises()
  await wrapper.findAll('button').find(button => button.text()==='تحميل الصلاحيات الحالية').trigger('click'); await flushPromises()
  await wrapper.get('select[aria-label="المستخدم"]').setValue('3'); await wrapper.findAll('button').find(button => button.text()==='إضافة مستخدم').trigger('click')
  await wrapper.findAll('button').find(button => button.text()==='حفظ الصلاحيات المعروضة').trigger('click'); await flushPromises()
  expect(api.post).toHaveBeenCalledWith('security/permissions/', { resource:'assets.asset',object_id:44,restricted:true,grants:[{ user:3,can_view:true,can_edit:false,can_download:false,can_preview:false }] }); wrapper.unmount()
})
it('guards the console against editor/viewer access', async () => {
  const route=routes.find(route => route.name==='security')
  for (const role of ['viewer','editor']) { useAuthStore().user={ role }; expect(await authGuard({ meta:route.meta })).toEqual({ name:'profile' }) }
})
it('discards a stale permission response after the selected asset changes', async () => {
  let resolveOld
  api.get.mockImplementation(url => url==='security/permissions/' ? new Promise(resolve => { resolveOld=resolve }) : Promise.resolve(url==='users/' ? listing([{ id:3,username:'editor' }]) : { data:storage }))
  api.post.mockResolvedValue({ data:{ updated:true } })
  const { wrapper }=await render(); await tab(wrapper,'صلاحيات العناصر')
  const picker=wrapper.findComponent(AssetPicker)
  picker.vm.$emit('update:modelValue', [{ id:44,original_filename:'first.jpg' }]); await flushPromises()
  await wrapper.findAll('button').find(button => button.text()==='تحميل الصلاحيات الحالية').trigger('click')
  picker.vm.$emit('update:modelValue', [{ id:45,original_filename:'second.jpg' }]); await flushPromises()
  resolveOld({ data:{ restricted:true,grants:[{ user:3,can_view:true,can_edit:true,can_download:true,can_preview:true }] } }); await flushPromises()
  expect(wrapper.findAll('button').some(button => button.text()==='حفظ الصلاحيات المعروضة')).toBe(false)
  expect(api.post).not.toHaveBeenCalled()
  wrapper.unmount()
})
it('requires a second deliberate action before recycling an original', async () => {
  const asset={ id:4,original_filename:'original.jpg',media_type:'image',category_labels:[],tag_labels:[],projects:[],occurrences:[],versions:[] }
  api.get.mockImplementation(url => Promise.resolve(url.endsWith('/related/') ? listing([]) : { data:asset })); api.delete.mockResolvedValue({ status:204 })
  const { wrapper,router }=await render(AssetDetailView,'/assets/4'); await wrapper.findAll('button').find(button => button.text()==='نقل إلى سلة المحذوفات').trigger('click')
  expect(api.delete).not.toHaveBeenCalled(); await wrapper.findAll('button').find(button => button.text()==='تأكيد النقل للسلة').trigger('click'); await flushPromises()
  expect(api.delete).toHaveBeenCalledWith('assets/4/'); expect(router.currentRoute.value.path).toBe('/library'); wrapper.unmount()
})
it('prevents editor uploads from accidentally becoming public in a sensitive project', async () => {
  useAuthStore().user={ role:'editor' }; api.get.mockResolvedValue({ data:{ formats:{ image:['.jpg'] } } })
  const { wrapper }=await render(MediaUpload,'/upload', { requiredSensitive:true })
  expect(wrapper.text()).toContain('اطلب من مدير النظام'); expect(wrapper.find('input[type="file"]').exists()).toBe(false); wrapper.unmount()
})
