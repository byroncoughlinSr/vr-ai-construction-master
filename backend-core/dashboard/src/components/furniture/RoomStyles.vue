<template>
  <q-card class="q-mt-lg">
    <q-card-section>
      <div class="row items-center q-mb-xs">
        <div class="text-h6 col">Room styles</div>
        <q-btn color="primary" icon="add" :label="`New ${TYPE_LABELS[tab].toLowerCase()} style`" @click="openEditor()" />
      </div>
      <div class="text-grey-7 q-mb-md">
        A saved look for a room: upholstery, wood finish, rug, bedding, wall paint and your own photo models.
        Ask for it in any house, e.g. "make the {{ TYPE_LABELS[tab].toLowerCase() }}
        {{ inTab[0]?.name || EXAMPLES[tab] }}". A colour you give a piece yourself still wins.
      </div>
      <div v-if="error" class="text-negative q-mb-sm">{{ error }}</div>

      <q-tabs v-model="tab" dense align="left" active-color="primary" indicator-color="primary" class="q-mb-md" no-caps>
        <q-tab v-for="t in roomTypes" :key="t" :name="t" :icon="TYPE_ICONS[t]" :label="TYPE_LABELS[t]">
          <q-badge v-if="countOf(t)" color="primary" floating rounded :label="countOf(t)" />
        </q-tab>
      </q-tabs>

      <div v-if="!inTab.length" class="text-grey-6">
        No {{ TYPE_LABELS[tab].toLowerCase() }} styles yet. These rooms keep each piece's own colours until you add one.
      </div>

      <div class="row q-col-gutter-md">
        <div v-for="s in inTab" :key="s.id" class="col-12 col-sm-6 col-md-4">
          <q-card flat bordered class="style-card">
            <RoomVignette :style-fields="s" :room-type="s.room_type" />
            <q-card-section class="q-pb-xs">
              <div class="text-subtitle1 ellipsis">{{ s.name }}</div>
              <div class="row items-center q-gutter-x-xs q-mt-xs">
                <span
                  v-for="key in swatchKeys(s)" :key="key" class="swatch" :style="{ background: s[key] as string }"
                  :title="`${COLOR_LABELS[key]}: ${s[key]}`"
                />
              </div>
              <div class="text-caption text-grey-7 q-mt-xs">{{ summary(s) }}</div>
            </q-card-section>
            <q-card-actions align="right">
              <q-btn flat dense icon="edit" label="Edit" @click="openEditor(s)" />
              <q-btn flat dense icon="delete" color="negative" :aria-label="`Delete ${s.name}`" @click="remove(s)" />
            </q-card-actions>
          </q-card>
        </div>
      </div>
    </q-card-section>

    <q-dialog v-model="editor.open">
      <q-card class="editor-card">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6 col">{{ editor.id ? `Edit ${editor.name}` : `New ${TYPE_LABELS[editor.roomType].toLowerCase()} style` }}</div>
          <q-btn flat round dense icon="close" v-close-popup />
        </q-card-section>

        <RoomVignette :style-fields="editor.style" :room-type="editor.roomType" class="q-mx-md q-mt-sm rounded-borders" />

        <q-card-section class="q-gutter-y-sm">
          <div class="row q-col-gutter-sm">
            <q-input
              v-model="editor.name" label="Name *" :hint="`What you'll call it, e.g. ${EXAMPLES[editor.roomType]}`"
              outlined dense class="col-12 col-sm-7"
            />
            <q-select
              v-model="editor.roomType" :options="roomTypes" label="Room" outlined dense class="col-12 col-sm-5"
              :option-label="o => TYPE_LABELS[o] || o" @update:model-value="changeType"
            />
          </div>

          <div class="text-overline text-grey-7">Furniture</div>
          <div class="row q-col-gutter-sm">
            <div v-for="key in colorKeys" :key="key" class="col-12 col-sm-6">
              <div class="color-field">
                <q-checkbox
                  :model-value="!!editor.style[key]" dense :label="COLOR_LABELS[key]"
                  @update:model-value="(on: boolean) => toggleColor(key, on)"
                />
                <input
                  v-if="editor.style[key]" v-model="editor.style[key]" type="color"
                  :aria-label="`${COLOR_LABELS[key]} colour`"
                >
                <span v-else class="text-caption text-grey-6">piece's own</span>
              </div>
              <div class="text-caption text-grey-6 field-hint">{{ COLOR_HINTS[key] }}</div>
            </div>
          </div>

          <div class="text-overline text-grey-7">Paint</div>
          <div class="row q-col-gutter-sm">
            <div class="col-12 col-sm-6 color-field">
              <q-checkbox :model-value="!!editor.style.wall_color" dense label="Walls" @update:model-value="(on: boolean) => toggleColor('wall_color', on)" />
              <input v-if="editor.style.wall_color" v-model="editor.style.wall_color" type="color" aria-label="Wall colour">
              <span v-else class="text-caption text-grey-6">unpainted</span>
            </div>
            <div class="col-12 col-sm-6 color-field">
              <q-checkbox :model-value="!!editor.style.ceiling_color" dense label="Ceiling" @update:model-value="(on: boolean) => toggleColor('ceiling_color', on)" />
              <input v-if="editor.style.ceiling_color" v-model="editor.style.ceiling_color" type="color" aria-label="Ceiling colour">
              <span v-else class="text-caption text-grey-6">unpainted</span>
            </div>
            <div class="col-12 col-sm-6 color-field">
              <q-checkbox v-model="hasAccent" dense label="Accent wall" />
              <input v-if="hasAccent" v-model="editor.style.accent_wall_color" type="color" aria-label="Accent wall colour">
            </div>
            <q-select
              v-if="hasAccent" v-model="editor.style.accent_wall_side" :options="sides" label="Which wall" outlined dense
              class="col-12 col-sm-6" :option-label="o => SIDE_LABELS[o] || o"
            />
          </div>
          <div class="text-caption text-grey-6">A room's own paint wins; the style fills in what the room doesn't set.</div>

          <StyleItems
            :model-value="editor.style.items ?? []" :choices="itemChoices" :models="models"
            :title="`${TYPE_LABELS[editor.roomType]} items`" @update:model-value="setItems"
          />

          <div v-if="editor.error" class="text-negative">{{ editor.error }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="Cancel" v-close-popup />
          <q-btn color="primary" label="Save" icon="save" :loading="editor.busy" :disable="!editor.name.trim()" @click="save" />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </q-card>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { apiClient } from 'src/services/api'
import RoomVignette from './RoomVignette.vue'
import StyleItems from './StyleItems.vue'
import type { StyleItem } from './StyleItems.vue'
import type { RoomStyleFields, RoomType } from './RoomVignette.vue'

// A saved room look, as GET /room-styles returns it (room_style_service.as_dict).
export interface RoomStyle extends RoomStyleFields {
  id: number
  name: string
  room_type: RoomType
}
type ColorKey = 'upholstery' | 'accent' | 'wood' | 'rug' | 'bedding' | 'vanity'
type PaintKey = 'wall_color' | 'accent_wall_color' | 'ceiling_color'

const props = defineProps<{ models: { id: number; name: string; status: string }[] }>()

const ENDPOINT = '/room-styles'
const TYPE_LABELS: Record<string, string> = {
  living: 'Living room', family: 'Family room', dining: 'Dining room', bedroom: 'Bedroom', office: 'Office', bathroom: 'Bathroom'
}
const TYPE_ICONS: Record<string, string> = {
  living: 'weekend', family: 'chair', dining: 'table_restaurant', bedroom: 'bed', office: 'desk', bathroom: 'bathtub'
}
const EXAMPLES: Record<string, string> = {
  living: 'Coastal living', family: 'Cozy cabin', dining: 'Walnut dining', bedroom: 'Quiet retreat', office: 'Dark study', bathroom: 'Spa bath'
}
const COLOR_LABELS: Record<string, string> = {
  upholstery: 'Upholstery', accent: 'Accent chairs', wood: 'Wood finish', rug: 'Rug', bedding: 'Bedding', vanity: 'Vanity',
  wall_color: 'Walls', accent_wall_color: 'Accent wall', ceiling_color: 'Ceiling'
}
const COLOR_HINTS: Record<string, string> = {
  upholstery: 'Sofas, sectionals, the desk chair', accent: 'Armchairs and recliners', wood: 'Tables, desks, dressers, shelves, frames',
  rug: 'Area rugs', bedding: 'The bed cover', vanity: 'The vanity cabinet'
}
const SIDE_LABELS: Record<string, string> = { front: 'Front (street side)', back: 'Back', left: 'Left', right: 'Right' }
// Something to start from when a colour is switched on and the type's defaults have none.
const FALLBACK: Record<string, string> = {
  upholstery: '#8a8f87', accent: '#b5835a', wood: '#8b6a4f', rug: '#c9bba4', bedding: '#e9e4da', vanity: '#f0ede6',
  wall_color: '#eeebe2', accent_wall_color: '#5b7c99', ceiling_color: '#f7f7f4'
}

const styles = ref<RoomStyle[]>([])
const roomTypes = ref<RoomType[]>(['living', 'family', 'dining', 'bedroom', 'office', 'bathroom'])
const colors = ref<Record<string, ColorKey[]>>({
  living: ['upholstery', 'accent', 'wood', 'rug'], family: ['upholstery', 'accent', 'wood', 'rug'], dining: ['wood', 'rug'],
  bedroom: ['bedding', 'wood', 'accent', 'rug'], office: ['upholstery', 'wood', 'accent', 'rug'], bathroom: ['vanity']
})
const pieces = ref<Record<string, string[]>>({})
const choicesByType = ref<Record<string, string[]>>({})
const sides = ref(['front', 'back', 'left', 'right'])
const defaults = ref<Record<string, RoomStyleFields>>({})
const tab = ref<RoomType>('living')
const error = ref('')
const editor = reactive({
  open: false, id: 0, name: '', roomType: 'living' as RoomType, style: {} as RoomStyleFields, busy: false, error: ''
})

const inTab = computed(() => styles.value.filter(s => s.room_type === tab.value))
const countOf = (t: string) => styles.value.filter(s => s.room_type === t).length
const colorKeys = computed(() => colors.value[editor.roomType] ?? [])
// Every piece type may be added; the room's usual ones come first.
const itemChoices = computed(() => {
  const all = choicesByType.value[editor.roomType] ?? pieces.value[editor.roomType] ?? []
  const have = editor.style.items?.map(i => i.type) ?? []
  return [...all, ...have.filter(t => !all.includes(t))]
})
const hasAccent = computed({
  get: () => !!editor.style.accent_wall_color,
  set: (on: boolean) => {
    editor.style.accent_wall_color = on ? (defaults.value[editor.roomType]?.accent_wall_color || FALLBACK.accent_wall_color) : null
    editor.style.accent_wall_side = on ? (editor.style.accent_wall_side || 'back') : null
  }
})

const modelName = (id: number) => props.models.find(m => m.id === id)?.name
// An older style (from before items) has only its models.
const itemsOf = (s: Partial<RoomStyleFields>): StyleItem[] =>
  s.items ?? Object.entries(s.models ?? {}).map(([type, id]) => ({ type, model_id: id, count: 1 }))
const modelsOf = (items: StyleItem[]) =>
  Object.fromEntries(items.filter(i => i.model_id != null).map(i => [i.type, i.model_id as number]))
const swatchKeys = (s: RoomStyle) =>
  [...(colors.value[s.room_type] ?? []), 'wall_color', 'accent_wall_color'].filter(k => s[k as keyof RoomStyle]) as (keyof RoomStyle)[]
const summary = (s: RoomStyle) => [
  s.wall_color ? 'painted walls' : null,
  s.accent_wall_color && s.accent_wall_side ? `${s.accent_wall_side} accent wall` : null,
  ...itemsOf(s).map(i => (i.model_id != null ? `${i.type}: ${modelName(i.model_id) ?? `model ${i.model_id}`}` : i.type) +
    (i.count > 1 ? ` ×${i.count}` : ''))
].filter(Boolean).join(' · ') || 'Colours only'

const errorMessage = (err: unknown, fallback: string) => {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = e.response?.data?.detail
  return typeof detail === 'string' ? detail : e.message || fallback
}

async function load() {
  try {
    const { data } = await apiClient.client.get(ENDPOINT)
    styles.value = data.styles ?? []
    if (data.room_types) roomTypes.value = data.room_types
    if (data.colors) colors.value = data.colors
    if (data.model_pieces) pieces.value = data.model_pieces
    if (data.item_choices) choicesByType.value = data.item_choices
    if (data.sides) sides.value = data.sides
    defaults.value = data.defaults ?? {}
  } catch (err) {
    error.value = errorMessage(err, 'Could not load the room styles')
  }
}

const FIELDS: (ColorKey | PaintKey | 'accent_wall_side')[] = [
  'upholstery', 'accent', 'wood', 'rug', 'bedding', 'vanity', 'wall_color', 'accent_wall_color', 'accent_wall_side', 'ceiling_color'
]

function pick(from: Partial<RoomStyleFields>): RoomStyleFields {
  const style = Object.fromEntries(FIELDS.map(k => [k, from[k] ?? null])) as unknown as RoomStyleFields
  style.items = itemsOf(from).map(i => ({ ...i }))
  style.models = modelsOf(style.items)
  return style
}

function openEditor(s?: RoomStyle) {
  const roomType = s?.room_type ?? tab.value
  const style = pick(s ?? defaults.value[roomType] ?? {})
  Object.assign(editor, { open: true, id: s?.id ?? 0, name: s?.name ?? '', roomType, style, busy: false, error: '' })
}

function changeType(t: RoomType) {
  editor.roomType = t
  // A new style takes the new room's starting palette; an edited one keeps its colours.
  // The items stay: a style may hold any piece.
  if (!editor.id) editor.style = { ...pick(defaults.value[t] ?? {}), items: editor.style.items, models: editor.style.models }
}

function toggleColor(key: ColorKey | PaintKey, on: boolean) {
  editor.style[key] = on ? (defaults.value[editor.roomType]?.[key] || FALLBACK[key]) : null
}

function setItems(items: StyleItem[]) {
  editor.style.items = items
  editor.style.models = modelsOf(items)
}

/** Give ``piece`` a photo model (adding the item), or take its model off (null). */
function setModel(piece: string, id: number | null) {
  const items = editor.style.items ?? []
  setItems(items.some(i => i.type === piece)
    ? items.map(i => (i.type === piece ? { ...i, model_id: id } : i))
    : id == null ? items : [...items, { type: piece, model_id: id, count: 1 }])
}

async function save() {
  editor.busy = true
  editor.error = ''
  try {
    const body = { name: editor.name.trim(), room_type: editor.roomType, style: editor.style }
    if (editor.id) await apiClient.client.put(`${ENDPOINT}/${editor.id}`, body)
    else await apiClient.client.post(ENDPOINT, body)
    editor.open = false
    tab.value = editor.roomType
    await load()
  } catch (err) {
    editor.error = errorMessage(err, 'Could not save the style')
  } finally {
    editor.busy = false
  }
}

async function remove(s: RoomStyle) {
  error.value = ''
  try {
    await apiClient.client.delete(`${ENDPOINT}/${s.id}`)
    styles.value = styles.value.filter(x => x.id !== s.id)
  } catch (err) {
    error.value = errorMessage(err, 'Could not delete the style')
  }
}

onMounted(load)
defineExpose({ load, save, openEditor, changeType, toggleColor, setModel, setItems, editor, styles, tab })
</script>

<style scoped>
.style-card { overflow: hidden; }
.swatch { display: inline-block; width: 18px; height: 18px; border-radius: 50%; border: 1px solid rgba(0, 0, 0, 0.15); }
.editor-card { width: 600px; max-width: 100%; }
.color-field { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 36px; }
.color-field input[type='color'] { width: 44px; height: 30px; border: none; background: none; cursor: pointer; padding: 0; }
.field-hint { margin-top: -4px; }
</style>
