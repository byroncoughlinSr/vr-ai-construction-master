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

const color = (key: string, label: string, group = 'furniture') => ({ key, label, kind: 'color', group, choices: [] })
const PAINT = [
  color('wall_color', 'Walls', 'paint'), color('accent_wall_color', 'Accent wall', 'paint'),
  { key: 'accent_wall_side', label: 'Accent wall side', kind: 'choice', group: 'paint', choices: ['front', 'back', 'left', 'right'] },
  color('ceiling_color', 'Ceiling', 'paint')
]
const fields = {
  kitchen: [
    color('cabinet', 'Cabinets', 'cabinetry'),
    { key: 'door', label: 'Cabinet doors', kind: 'choice', group: 'cabinetry', choices: ['flat', 'shaker', 'raised'] },
    { key: 'crown', label: 'Crown moulding', kind: 'flag', group: 'cabinetry', choices: [] },
    { key: 'backsplash', label: 'Backsplash', kind: 'choice', group: 'cabinetry', choices: ['none', 'tile', 'mosaic'] },
    color('backsplash_color', 'Backsplash colour', 'cabinetry'),
    color('wood', 'Wood finish'), ...PAINT
  ],
  living: [color('upholstery', 'Upholstery'), color('wood', 'Wood finish'), ...PAINT],
  bedroom: [color('bedding', 'Bedding'), color('wood', 'Wood finish'), ...PAINT]
}
const blank = (type: keyof typeof fields) => Object.fromEntries(fields[type].map(f => [f.key, null]))
const defaults = {
  kitchen: { ...blank('kitchen'), cabinet: '#f2f1ec', door: 'flat', crown: false, backsplash: 'none', backsplash_color: '#d9d6cf', items: [] },
  living: { ...blank('living'), upholstery: '#8a8f87', wood: '#8b6a4f', wall_color: '#eeebe2', items: [] },
  bedroom: { ...blank('bedroom'), bedding: '#e9e4da', wood: '#a07e5c', items: [] }
}
const farmhouse = {
  ...defaults.kitchen, id: 3, name: 'Farmhouse', room_type: 'kitchen', door: 'shaker', crown: true,
  items: [{ type: 'stove', model_id: 7, count: 1 }], models: { stove: 7 }
}
const coastal = {
  ...defaults.living, id: 1, name: 'Coastal living', room_type: 'living', accent_wall_color: '#5b7c99', accent_wall_side: 'back',
  items: [{ type: 'sofa', model_id: 7, count: 1 }], models: { sofa: 7 }
}
const listing = {
  styles: [farmhouse, coastal], defaults, fields,
  room_types: ['kitchen', 'living', 'family', 'dining', 'bedroom', 'office', 'bathroom'],
  item_choices: { kitchen: ['refrigerator', 'stove', 'dishwasher'], living: ['sofa', 'armchair'] }
}
const models = [{ id: 7, name: 'Range cooker', status: 'ready' }, { id: 8, name: 'Bed', status: 'ready' }]
const mountIt = () => mount(RoomStyles, { props: { models }, global: { plugins: [Quasar] } })

describe('RoomStyles', () => {
  beforeEach(() => {
    get.mockReset(); post.mockReset(); put.mockReset(); del.mockReset()
    get.mockResolvedValue({ data: listing })
  })

  it('lists the styles of the room chosen in the dropdown, kitchens included', async () => {
    const wrapper = mountIt()
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/room-styles')
    expect(wrapper.text()).toContain('Farmhouse')
    expect(wrapper.text()).toContain('Shaker cabinet doors · crown moulding · stove: Range cooker')
    expect(wrapper.text()).not.toContain('Coastal living')
    const vm = wrapper.vm as any
    vm.room = 'living'
    await flushPromises()
    expect(wrapper.text()).toContain('Coastal living')
    expect(wrapper.text()).toContain('painted walls · back accent wall · sofa: Range cooker')
    wrapper.unmount()
  })

  it('edits a style with the fields its room type has', async () => {
    const wrapper = mountIt()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openEditor()
    expect(Object.keys(vm.editor.style).sort()).toEqual([...fields.kitchen.map(f => f.key), 'items'].sort())
    expect(vm.editor.style.cabinet).toBe('#f2f1ec')
    vm.editor.name = ' Galley '
    vm.editor.style.backsplash = 'mosaic'
    vm.toggleColor('accent_wall_color', true)
    expect(vm.editor.style.accent_wall_side).toBe('back')
    post.mockResolvedValue({ data: {} })
    await vm.save()
    const body = post.mock.calls[0][1]
    expect(body).toMatchObject({ name: 'Galley', room_type: 'kitchen' })
    expect(body.style).toMatchObject({ backsplash: 'mosaic', accent_wall_color: '#5b7c99', accent_wall_side: 'back', items: [] })
    expect(body.style).not.toHaveProperty('upholstery')
    wrapper.unmount()
  })

  it('a new style takes the new room type defaults; an edited one keeps the fields both types have, and its items', async () => {
    const wrapper = mountIt()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.openEditor()
    vm.setItems([{ type: 'piano', model_id: null, count: 1 }])
    vm.changeType('bedroom')
    expect(vm.editor.style).toMatchObject({ bedding: '#e9e4da', wood: '#a07e5c', items: [{ type: 'piano', model_id: null, count: 1 }] })
    expect(vm.editor.style).not.toHaveProperty('cabinet')

    vm.openEditor(coastal)
    vm.changeType('kitchen')
    expect(vm.editor.style.wall_color).toBe('#eeebe2') // shared with a living room: kept
    expect(vm.editor.style.cabinet).toBe('#f2f1ec') // new to it: from the kitchen defaults
    expect(vm.editor.style).not.toHaveProperty('upholstery')
    expect(vm.editor.style.items).toEqual([{ type: 'sofa', model_id: 7, count: 1 }])
    put.mockResolvedValue({ data: {} })
    await vm.save()
    expect(put).toHaveBeenCalledWith('/room-styles/1', expect.objectContaining({ room_type: 'kitchen' }))
    expect(vm.room).toBe('kitchen')
    wrapper.unmount()
  })

  it('deletes a style', async () => {
    del.mockResolvedValue({ data: {} })
    const wrapper = mountIt()
    await flushPromises()
    await wrapper.find('[aria-label="Delete Farmhouse"]').trigger('click')
    await flushPromises()
    expect(del).toHaveBeenCalledWith('/room-styles/3')
    expect(wrapper.text()).toContain('No kitchen styles yet')
    wrapper.unmount()
  })
})
