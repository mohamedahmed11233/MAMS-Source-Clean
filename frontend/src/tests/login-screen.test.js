import { afterEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginView from '../views/LoginView.vue'
import { useAuthStore } from '../stores/auth'
let wrapper
afterEach(()=>wrapper?.unmount())
async function render(path = '/login?redirect=/dashboard') {
  const pinia=createPinia(), auth=useAuthStore(pinia)
  const router=createRouter({history:createMemoryHistory(),routes:[{path:'/system-status',component:{template:'<div>Health</div>'}},{path:'/login',component:LoginView},{path:'/dashboard',component:{template:'<div>Dashboard</div>'}}]})
  await router.push(path)
  wrapper=mount(LoginView,{global:{plugins:[pinia,router]}})
  return {auth,router}
}
it.each(['/login', '/login?redirect=/dashboard'])('opens the dashboard after successful authentication from %s',async path=>{
  const {auth,router}=await render(path);auth.login=vi.fn().mockResolvedValue()
  expect(wrapper.text()).toContain('مركز تجميع المعلومات')
  await wrapper.get('input[name="username"]').setValue('editor')
  await wrapper.get('input[name="password"]').setValue('example-password')
  await wrapper.get('form').trigger('submit');await flushPromises()
  expect(auth.login).toHaveBeenCalledWith('editor','example-password')
  expect(router.currentRoute.value.path).toBe('/dashboard')
  expect(wrapper.get('input[name="password"]').element.value).toBe('')
})
it('retains Arabic failure feedback and clears the password after failure',async()=>{
  const {auth,router}=await render()
  auth.login=vi.fn(async()=>{auth.error='اسم المستخدم أو كلمة المرور غير صحيحة.';throw new Error('invalid')})
  await wrapper.get('input[name="password"]').setValue('invalid')
  await wrapper.get('form').trigger('submit');await flushPromises()
  expect(wrapper.get('[role="alert"]').text()).toContain('غير صحيحة')
  expect(router.currentRoute.value.path).toBe('/login')
  expect(wrapper.get('input[name="password"]').element.value).toBe('')
})
it('toggles password visibility without submitting and reports Caps Lock',async()=>{
  const {auth}=await render();auth.login=vi.fn()
  const password=wrapper.get('input[name="password"]')
  await password.setValue('example')
  await wrapper.get('button[type="button"]').trigger('click')
  expect(password.attributes('type')).toBe('text')
  expect(auth.login).not.toHaveBeenCalled()
  await wrapper.get('button[type="button"]').trigger('click')
  expect(password.attributes('type')).toBe('password')
  const event=new KeyboardEvent('keyup',{bubbles:true})
  Object.defineProperty(event,'getModifierState',{value:()=>true})
  password.element.dispatchEvent(event)
  await flushPromises()
  expect(wrapper.get('.hint').text()).toContain('Caps Lock')
  await password.trigger('blur')
  expect(wrapper.get('.hint').text()).toBe('')
})
