import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import { Quasar } from 'quasar'
import StyleItems from '../StyleItems.vue'

const models = [{ id: 7, name: 'Oak table', status: 'ready' }, { id: 8, name: 'Pending', status: 'generating' }]
const mountIt = (items = [{ type: 'stove', model_id: null, count: 1 }]) =>
  mount(StyleItems, {
    props: { modelValue: items, choices: ['stove', 'dishwasher', 'kitchen table'], models },
    global: { plugins: [Quasar] }
  })

describe('StyleItems', () => {
  it('adds, changes and removes items', () => {
    const wrapper = mountIt()
    const vm = wrapper.vm as any
    vm.add('dishwasher')
    expect(wrapper.emitted('update:modelValue')![0][0]).toEqual([
      { type: 'stove', model_id: null, count: 1 }, { type: 'dishwasher', model_id: null, count: 1 }])
    vm.change(0, { model_id: 7, count: 3 })
    expect(wrapper.emitted('update:modelValue')![1][0]).toEqual([{ type: 'stove', model_id: 7, count: 3 }])
    vm.remove(0)
    expect(wrapper.emitted('update:modelValue')![2][0]).toEqual([])
    expect(wrapper.text()).toContain('Add item')
    wrapper.unmount()
  })
})
