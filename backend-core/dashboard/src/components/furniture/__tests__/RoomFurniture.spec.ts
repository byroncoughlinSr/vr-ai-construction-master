import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { Quasar } from 'quasar'
import RoomFurniture from '../RoomFurniture.vue'

const get = vi.fn()
const put = vi.fn()

vi.mock('src/services/api', () => ({
  apiClient: { client: { get: (...a: unknown[]) => get(...a), put: (...a: unknown[]) => put(...a) } }
}))

const kitchen = {
  name: 'Kitchen', kind: 'kitchen', level: 0, auto: true, style: null,
  items: [{ type: 'counter' }, { type: 'kitchen island', seats: 2 }]
}
const living = { name: 'Living Room', kind: 'living', level: 0, auto: false, style: null, items: [{ type: 'sofa' }] }
const listing = {
  version: 3, rooms: [kitchen, living], piece_types: ['counter', 'dishwasher', 'sofa', 'kitchen island'],
  room_styles: [{ name: 'Coastal', room_type: 'living' }, { name: 'Farmhouse', room_type: 'kitchen' }]
}

describe('RoomFurniture', () => {
  beforeEach(() => {
    get.mockReset(); put.mockReset()
    get.mockImplementation((url: string) => Promise.resolve(
      { data: url === '/furniture/models' ? { models: [{ id: 7, name: 'Oak table', status: 'ready' }] } : listing }))
  })

  it('edits a room and saves only what changed', async () => {
    const saved = { ...kitchen, auto: false, style: 'Farmhouse', items: [{ type: 'counter' }, { type: 'dishwasher' }] }
    put.mockResolvedValue({ data: { version: 3, room: saved } })
    const wrapper = mount(RoomFurniture, { props: { projectId: 5 }, global: { plugins: [Quasar] } })
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/projects/5/furniture')
    const vm = wrapper.vm as any
    expect(vm.roomName).toBe('Kitchen')
    expect(wrapper.text()).toContain('Furnished automatically')

    vm.removeItem(1)
    vm.addItem('dishwasher')
    vm.patch(0, { color: '#ffffff', count: 1 })
    vm.draft.style = 'Farmhouse'
    expect(vm.dirty).toBe(true)
    await vm.save()
    expect(put).toHaveBeenCalledWith('/projects/5/furniture/room', {
      room: 'Kitchen', items: [{ type: 'counter', color: '#ffffff' }, { type: 'dishwasher' }], style: 'Farmhouse'
    })
    expect(wrapper.emitted('changed')).toHaveLength(1)
    expect(vm.dirty).toBe(false)
    expect(vm.rooms[0].style).toBe('Farmhouse')

    vm.roomName = 'Living Room'
    await flushPromises()
    vm.patch(0, { name: 'My couch' })
    await vm.save()
    expect(put.mock.calls[1][1]).toEqual({ room: 'Living Room', items: [{ type: 'sofa', name: 'My couch' }] })
    wrapper.unmount()
  })

  it("lists the styles for the room's kind first", async () => {
    const wrapper = mount(RoomFurniture, { props: { projectId: 5 }, global: { plugins: [Quasar] } })
    await flushPromises()
    const vm = wrapper.vm as any
    expect(vm.roomStyleOptions.map((o: { value: string }) => o.value)).toEqual(['Farmhouse', 'Coastal'])
    vm.roomName = 'Living Room'
    await flushPromises()
    expect(vm.roomStyleOptions.map((o: { value: string }) => o.value)).toEqual(['Coastal', 'Farmhouse'])
    wrapper.unmount()
  })

  it('gives a room back to automatic furnishing', async () => {
    put.mockResolvedValue({ data: { version: 3, room: { ...living, auto: true } } })
    const wrapper = mount(RoomFurniture, { props: { projectId: 5 }, global: { plugins: [Quasar] } })
    await flushPromises()
    const vm = wrapper.vm as any
    vm.roomName = 'Living Room'
    await vm.reset()
    expect(put).toHaveBeenCalledWith('/projects/5/furniture/room', { room: 'Living Room', reset: true })
    wrapper.unmount()
  })
})
