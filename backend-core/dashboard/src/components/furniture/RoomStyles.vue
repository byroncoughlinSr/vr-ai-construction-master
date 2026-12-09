<template>
  <q-card class="q-mt-lg">
    <q-card-section>
      <div class="row items-center q-col-gutter-sm q-mb-xs">
        <div class="text-h6 col-12 col-sm">Room styles</div>
        <q-select
          v-model="room" :options="roomTypes" label="Room" outlined dense options-dense class="col-12 col-sm-auto room-select"
          :option-label="labelOf" aria-label="Room the styles are for"
        >
          <template #option="scope">
            <q-item v-bind="scope.itemProps">
              <q-item-section avatar><q-icon :name="TYPE_ICONS[scope.opt] || 'meeting_room'" /></q-item-section>
              <q-item-section>{{ labelOf(scope.opt) }}</q-item-section>
              <q-item-section v-if="countOf(scope.opt)" side><q-badge color="primary" :label="countOf(scope.opt)" /></q-item-section>
            </q-item>
          </template>
        </q-select>
        <div class="col-12 col-sm-auto">
          <q-btn color="primary" icon="add" :label="`New ${labelOf(room).toLowerCase()} style`" @click="openEditor()" />
        </div>
      </div>
      <div class="text-grey-7 q-mb-md">
        A saved look for a room — colours, finishes, paint and your own photo models. Ask for it in any house, e.g.
        "make the {{ labelOf(room).toLowerCase() }} {{ shown[0]?.name || EXAMPLES[room] || 'Modern' }}".
        A colour you give a piece yourself still wins.
      </div>
      <div v-if="error" class="text-negative q-mb-sm">{{ error }}</div>

      <div v-if="!shown.length" class="text-grey-6">
        No {{ labelOf(room).toLowerCase() }} styles yet. These rooms keep each piece's own colours until you add one.
      </div>

      <div class="row q-col-gutter-md">
        <div v-for="s in shown" :key="s.id" class="col-12 col-sm-6 col-md-4">
          <q-card flat bordered class="style-card">
            <RoomVignette :style-fields="s" :room-type="s.room_type" />
            <q-card-section class="q-pb-xs">
              <div class="text-subtitle1 ellipsis">{{ s.name }}</div>
              <div class="row items-center q-gutter-x-xs q-mt-xs">
                <span
                  v-for="f in swatches(s)" :key="f.key" class="swatch" :style="{ background: s[f.key] as string }"
                  :title="`${f.label}: ${s[f.key]}`"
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
          <div class="text-h6 col">{{ editor.id ? `Edit ${editor.name}` : `New ${labelOf(editor.roomType).toLowerCase()} style` }}</div>
          <q-btn v-close-popup flat round dense icon="close" aria-label="Close" />
        </q-card-section>

        <RoomVignette :style-fields="editor.style" :room-type="editor.roomType" class="q-mx-md q-mt-sm rounded-borders" />

        <q-card-section class="q-gutter-y-sm">
          <div class="row q-col-gutter-sm">
            <q-input
              v-model="editor.name" label="Name *" :hint="`What you'll call it, e.g. ${EXAMPLES[editor.roomType] || 'Modern'}`"
              outlined dense class="col-12 col-sm-7"
            />
            <q-select
              :model-value="editor.roomType" :options="roomTypes" label="Room" outlined dense class="col-12 col-sm-5"
              :option-label="labelOf" @update:model-value="changeType"
            />
          </div>

          <template v-for="group in GROUPS" :key="group.key">
            <template v-if="fieldsIn(group.key).length">
              <div class="text-overline text-grey-7">{{ group.label }}</div>
              <div class="row q-col-gutter-sm">
                <template v-for="f in fieldsIn(group.key)" :key="f.key">
                  <div v-if="f.kind === 'color'" class="col-12 col-sm-6">
                    <div class="color-field">
                      <q-checkbox
                        :model-value="!!editor.style[f.key]" dense :label="f.label"
                        @update:model-value="(on: boolean) => toggleColor(f.key, on)"
                      />
                      <input
                        v-if="editor.style[f.key]" v-model="editor.style[f.key]" type="color" :aria-label="`${f.label} colour`"
                      >
                      <span v-else class="text-caption text-grey-6">{{ group.key === 'paint' ? 'unpainted' : "piece's own" }}</span>
                    </div>
                    <div v-if="HINTS[f.key]" class="text-caption text-grey-6 field-hint">{{ HINTS[f.key] }}</div>
                  </div>
                  <q-select
                    v-else-if="f.kind === 'choice'" v-model="editor.style[f.key]" :options="f.choices" :label="f.label"
                    outlined dense class="col-12 col-sm-6" :option-label="(o: string) => CHOICE_LABELS[o] || o"
                  />
                  <q-toggle v-else v-model="editor.style[f.key]" :label="f.label" class="col-12 col-sm-6" />
                </template>
              </div>
            </template>
          </template>
          <div class="text-caption text-grey-6">A room's own paint wins; the style fills in what the room doesn't set.</div>

          <StyleItems
            :model-value="editor.style.items ?? []" :choices="itemChoices" :models="models"
            :title="`${labelOf(editor.roomType)} items`" @update:model-value="setItems"
          />

          <div v-if="editor.error" class="text-negative">{{ editor.error }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn v-close-popup flat label="Cancel" />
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

/** One field of a room type's style, as GET /room-styles describes it (room_style_service.Field). */
export interface StyleField {
  key: string
  label: string
  kind: 'color' | 'choice' | 'flag'
  group: 'cabinetry' | 'furniture' | 'paint'
  choices: string[]
}

/** A saved room look, as GET /room-styles lists it (room_style_service.as_dict). */
export interface RoomStyle extends RoomStyleFields {
  id: number
  name: string
  room_type: RoomType
}

const props = defineProps<{ models: { id: number; name: string; status: string }[] }>()

const ENDPOINT = '/room-styles'
const GROUPS = [
  { key: 'cabinetry', label: 'Cabinets and counters' },
  { key: 'furniture', label: 'Furniture' },
  { key: 'paint', label: 'Paint' }
] as const
const TYPE_LABELS: Record<string, string> = {
  kitchen: 'Kitchen', living: 'Living room', family: 'Family room', dining: 'Dining room', bedroom: 'Bedroom',
  office: 'Office', bathroom: 'Bathroom'
}
const TYPE_ICONS: Record<string, string> = {
  kitchen: 'kitchen', living: 'weekend', family: 'chair', dining: 'table_restaurant', bedroom: 'bed', office: 'desk',
  bathroom: 'bathtub'
}
const EXAMPLES: Record<string, string> = {
  kitchen: 'Farmhouse kitchen', living: 'Coastal living', family: 'Cozy cabin', dining: 'Walnut dining',
  bedroom: 'Quiet retreat', office: 'Dark study', bathroom: 'Spa bath'
}
const HINTS: Record<string, string> = {
  upholstery: 'Sofas, sectionals, the desk chair', accent: 'Armchairs and recliners',
  wood: 'Tables, desks, dressers, shelves, frames', rug: 'Area rugs', bedding: 'The bed cover', vanity: 'The vanity cabinet',
  fleck: 'Speckles in a granite countertop'
}
const CHOICE_LABELS: Record<string, string> = {
  flat: 'Flat', shaker: 'Shaker', raised: 'Raised panel', solid: 'Solid doors', glass: 'Glass fronts', none: 'None',
  tile: 'Tile', mosaic: 'Mosaic strips', front: 'Front (street side)', back: 'Back', left: 'Left', right: 'Right'
}
/** A starting colour for a field switched on that the room type's defaults leave empty. */
const FALLBACK: Record<string, string> = {
  upholstery: '#8a8f87', accent: '#b5835a', wood: '#8b6a4f', rug: '#c9bba4', bedding: '#e9e4da', vanity: '#f0ede6',
  cabinet: '#f2f1ec', handle: '#c3c6c9', top: '#e6e1d8', fleck: '#8f8a80', backsplash_color: '#d9d6cf',
  wall_color: '#eeebe2', accent_wall_color: '#5b7c99', ceiling_color: '#f7f7f4'
}
/** Fields that only mean something when another is set: shown only then. */
const SHOWN_WHEN: Record<string, (s: RoomStyleFields) => boolean> = {
  accent_wall_side: s => !!s.accent_wall_color,
  backsplash_color: s => !!s.backsplash && s.backsplash !== 'none'
}

const styles = ref<RoomStyle[]>([])
const roomTypes = ref<RoomType[]>(['kitchen', 'living', 'family', 'dining', 'bedroom', 'office', 'bathroom'])
const fields = ref<Record<string, StyleField[]>>({})
const itemChoicesByType = ref<Record<string, string[]>>({})
const defaults = ref<Record<string, RoomStyleFields>>({})
const room = ref<RoomType>('kitchen')
const error = ref('')
const editor = reactive({
  open: false, id: 0, name: '', roomType: 'kitchen' as RoomType, style: {} as RoomStyleFields, busy: false, error: ''
})

const labelOf = (t: string) => TYPE_LABELS[t] || t.charAt(0).toUpperCase() + t.slice(1)
const shown = computed(() => styles.value.filter(s => s.room_type === room.value))
const countOf = (t: string) => styles.value.filter(s => s.room_type === t).length

/** The editor's fields in [group], those that depend on another left out while it is unset. */
const fieldsIn = (group: string) =>
  (fields.value[editor.roomType] ?? []).filter(f => f.group === group && (SHOWN_WHEN[f.key]?.(editor.style) ?? true))

/** Every piece type may be added; the room's usual ones come first. */
const itemChoices = computed(() => {
  const all = itemChoicesByType.value[editor.roomType] ?? []
  const have = editor.style.items?.map(i => i.type) ?? []
  return [...all, ...have.filter(t => !all.includes(t))]
})

const modelName = (id: number) => props.models.find(m => m.id === id)?.name

/** The colour fields [s] sets, for its swatches. */
const swatches = (s: RoomStyle) => (fields.value[s.room_type] ?? []).filter(f => f.kind === 'color' && s[f.key])

/** One line on what [s] does beyond its colours: choices, flags, paint and items. */
const summary = (s: RoomStyle) => {
  const own = fields.value[s.room_type] ?? []
  const choices = own
    .filter(f => f.kind === 'choice' && f.key !== 'accent_wall_side' && s[f.key] && s[f.key] !== 'none')
    .map(f => `${CHOICE_LABELS[s[f.key] as string] ?? s[f.key]} ${f.label.toLowerCase()}`)
  const flags = own.filter(f => f.kind === 'flag' && s[f.key]).map(f => f.label.toLowerCase())
  const items = (s.items ?? []).map(i =>
    (i.model_id != null ? `${i.type}: ${modelName(i.model_id) ?? `model ${i.model_id}`}` : i.type) + (i.count > 1 ? ` ×${i.count}` : ''))
  return [
    ...choices, ...flags,
    s.wall_color ? 'painted walls' : null,
    s.accent_wall_color && s.accent_wall_side ? `${s.accent_wall_side} accent wall` : null,
    ...items
  ].filter(Boolean).join(' · ') || 'Colours only'
}

/** The server's message in [err], else [fallback]. */
const errorMessage = (err: unknown, fallback: string) => {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = e.response?.data?.detail
  return typeof detail === 'string' ? detail : e.message || fallback
}

/** Load the styles and the field registry they are edited with. */
async function load() {
  try {
    const { data } = await apiClient.client.get(ENDPOINT)
    styles.value = data.styles ?? []
    if (data.room_types) roomTypes.value = data.room_types
    fields.value = data.fields ?? {}
    itemChoicesByType.value = data.item_choices ?? {}
    defaults.value = data.defaults ?? {}
  } catch (err) {
    error.value = errorMessage(err, 'Could not load the room styles')
  }
}

/**
 * The editable look of a [type] room: each of its fields from [from], else from the
 * type's defaults, plus a copy of the items.
 */
function pick(type: string, from: Partial<RoomStyleFields>): RoomStyleFields {
  const base = defaults.value[type] ?? {}
  const style: RoomStyleFields = Object.fromEntries(
    (fields.value[type] ?? []).map(f => [f.key, f.key in from ? from[f.key] ?? null : base[f.key] ?? null])
  )
  style.items = (from.items ?? base.items ?? []).map(i => ({ ...i }))
  return style
}

/** Open the editor on [s], or on a new style for the room chosen above. */
function openEditor(s?: RoomStyle) {
  const roomType = s?.room_type ?? room.value
  Object.assign(editor, {
    open: true, id: s?.id ?? 0, name: s?.name ?? '', roomType, style: pick(roomType, s ?? {}), busy: false, error: ''
  })
}

/**
 * Make the style being edited one for a [type] room: a new style starts from that type's
 * defaults; an edited one keeps the fields the two types share. The items stay either way.
 */
function changeType(type: RoomType) {
  const keep = editor.id ? editor.style : { items: editor.style.items }
  editor.roomType = type
  editor.style = pick(type, keep)
}

/** Switch colour field [key] on (from the defaults) or off (the piece's own). */
function toggleColor(key: string, on: boolean) {
  editor.style[key] = on ? ((defaults.value[editor.roomType]?.[key] as string | null) || FALLBACK[key] || '#cccccc') : null
  if (key === 'accent_wall_color') editor.style.accent_wall_side = on ? (editor.style.accent_wall_side || 'back') : null
}

/** Replace the style's items. */
function setItems(items: StyleItem[]) {
  editor.style.items = items
}

/** Save the style being edited (POST a new one, PUT an edited one) and reload. */
async function save() {
  editor.busy = true
  editor.error = ''
  try {
    const body = { name: editor.name.trim(), room_type: editor.roomType, style: editor.style }
    if (editor.id) await apiClient.client.put(`${ENDPOINT}/${editor.id}`, body)
    else await apiClient.client.post(ENDPOINT, body)
    editor.open = false
    room.value = editor.roomType
    await load()
  } catch (err) {
    editor.error = errorMessage(err, 'Could not save the style')
  } finally {
    editor.busy = false
  }
}

/** Delete style [s]. */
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
defineExpose({ load, save, openEditor, changeType, toggleColor, setItems, editor, styles, room })
</script>

<style scoped>
.style-card { overflow: hidden; }
.room-select { min-width: 190px; }
.swatch { display: inline-block; width: 18px; height: 18px; border-radius: 50%; border: 1px solid rgba(0, 0, 0, 0.15); }
.editor-card { width: 620px; max-width: 100%; }
.color-field { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 36px; }
.color-field input[type='color'] { width: 44px; height: 30px; border: none; background: none; cursor: pointer; padding: 0; }
.field-hint { margin-top: -4px; }
</style>
