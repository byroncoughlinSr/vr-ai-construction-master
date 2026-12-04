import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { Quasar } from 'quasar'
import RoomStyles from '../RoomStyles.vue'

const get = vi.fn()
const post = vi.fn()
const put = vi.fn()
const del = vi.fn()

vi.mock('src/services/api', () => ({
  apiClient: {
    client: {
      get: (...args: unknown[]) => get(...args),
      post: (...args: unknown[]) => post(...args),
      put: (...args: unknown[]) => put(...args),
      delete: (...args: unknown[]) => del(...args)
    }
  }
}))

const empty = {
  upholstery: null, accent: null, wood: null, rug: null, bedding: null, vanity: null,
  wall_color: null, accent_wall_color: null, accent_wall_side: null, ceiling_color: null, models: {}
}
const defaults = {
  living: { ...empty, upholstery: '#8a8f87', wood: '#8b6a4f', wall_color: '#eeebe2' },
  bedroom: { ...empty, bedding: '#e9e4da', wood: '#a07e5c' },
  bathroom: { ...empty, vanity: '#f0ede6' }
}
const coastal = {
  ...empty, id: 1, name: 'Coastal living', room_type: 'living', upholstery: '#f2efe6', wall_color: '#e8efef',
  accent_wall_color: '#5b7c99', accent_wall_side: 'back', models: { sofa: 7 }, created_at: null
}
const retreat = { ...empty, id: 2, name: 'Quiet retreat', room_type: 'bedroom', bedding: '#e9e4da', created_at: null }
const listing = {
  styles: [coastal, retreat], defaults,
  room_types: ['living', 'family', 'dining', 'bedroom', 'office', 'bathroom'],
  model_pieces: { living: ['sofa', 'armchair'], bedroom: ['bed', 'dresser'], bathroom: ['vanity'] }
}
const models = [{ id: 7, name: 'Sectional sofa', status: 'ready' }, { id: 8, name: 'Bed', status: 'ready' }]
const mountIt = () => mount(RoomStyles, { props: { models }, global: { plugins: [Quasar] } })

describe('RoomStyles', () => {
  beforeEach(() => { get.mockReset(); post.mockReset(); put.mockReset(); del.mockReset() })

  it('lists the styles of the chosen kind of room with their pieces', async () => {
    get.mockResolvedValue({ data: listing })
    const wrapper = mountIt()
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/room-styles')
    expect(wrapper.text()).toContain('Coastal living')
    expect(wrapper.text()).toContain('painted walls · back accent wall · sofa: Sectional sofa')
    expect(wrapper.text()).not.toContain('Quiet retreat')
    const vm = wrapper.vm as any
    vm.tab = 'bedroom'
    await flushPromises()
    expect(wrapper.text()).toContain('Quiet retreat')
    wrapper.unmount()
  })

  it('makes a new style from the room type defaults and edits one', async () => {
    get.mockResolvedValue({ data: listing })
    post.mockResolvedValue({ data: {} })
    put.mockResolvedValue({ data: {} })
    const wrapper = mountIt()
    await flushPromises()
    const vm = wrapper.vm as any

    vm.openEditor()
    vm.editor.name = ' Spa bath '
    vm.changeType('bathroom')
    vm.toggleColor('wall_color', true)
    await vm.save()
    expect(post).toHaveBeenCalledWith('/room-styles', {
      name: 'Spa bath', room_type: 'bathroom', style: { ...defaults.bathroom, wall_color: '#eeebe2', items: [] }
    })
    expect(vm.tab).toBe('bathroom')

    vm.openEditor(retreat)
    expect(vm.editor.style).not.toHaveProperty('created_at')
    vm.setModel('bed', 8)
    vm.toggleColor('wood', false)
    await vm.save()
    expect(put).toHaveBeenCalledWith('/room-styles/2', expect.objectContaining({ name: 'Quiet retreat', room_type: 'bedroom' }))
    expect(put.mock.calls[0][1].style.models).toEqual({ bed: 8 })
    expect(put.mock.calls[0][1].style.items).toEqual([{ type: 'bed', model_id: 8, count: 1 }])
    expect(put.mock.calls[0][1].style.wood).toBeNull()
    wrapper.unmount()
  })

  it('keeps the items when the room type changes (a style may hold any piece)', async () => {
    get.mockResolvedValue({ data: listing })
    const wrapper = mountIt()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openEditor(coastal)
    vm.changeType('bedroom')
    expect(vm.editor.style.items).toEqual([{ type: 'sofa', model_id: 7, count: 1 }])
    expect(vm.editor.style.upholstery).toBe('#f2efe6') // an edited style keeps its colours
    wrapper.unmount()
  })

  it('adds and removes any number of items', async () => {
    get.mockResolvedValue({ data: { ...listing, item_choices: { living: ['sofa', 'armchair', 'piano', 'dishwasher'] } } })
    const wrapper = mountIt()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openEditor(coastal)
    vm.setItems([...vm.editor.style.items, { type: 'piano', model_id: null, count: 1 }, { type: 'armchair', model_id: 8, count: 2 }])
    expect(vm.editor.style.models).toEqual({ sofa: 7, armchair: 8 })
    vm.setItems(vm.editor.style.items.filter((i: { type: string }) => i.type !== 'sofa'))
    expect(vm.editor.style.items.map((i: { type: string }) => i.type)).toEqual(['piano', 'armchair'])
    expect(vm.editor.style.models).toEqual({ armchair: 8 })
    wrapper.unmount()
  })
})
