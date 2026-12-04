<template>
  <div class="room-furniture">
    <div class="row items-center q-gutter-sm q-mb-sm">
      <div class="text-subtitle2 col-auto">Furniture by room</div>
      <q-select
        v-model="roomName" :options="roomOptions" label="Room" outlined dense emit-value map-options
        class="col" style="max-width: 280px" :disable="busy"
      />
      <q-badge v-if="room?.auto" color="grey-6" label="Furnished automatically" />
      <q-badge v-if="dirty" color="orange" label="Unsaved changes" />
    </div>
    <div v-if="error" class="text-negative q-mb-sm">{{ error }}</div>

    <template v-if="room && draft">
      <!-- A saved style: picking one adds its items that the room lacks (on Save) -->
      <div class="row q-col-gutter-sm q-mb-sm">
        <q-select
          v-if="room.kind === 'kitchen'" v-model="draft.kitchen_style" :options="kitchenStyles" label="Kitchen style"
          outlined dense clearable class="col-12 col-sm-6" hint="Its items are added when you save"
        />
        <q-select
          v-else v-model="draft.style" :options="roomStyleOptions" label="Room style" outlined dense clearable
          emit-value map-options class="col-12 col-sm-6" hint="Its items are added when you save"
        />
      </div>

      <div v-if="!draft.items.length" class="text-caption text-grey-6 q-mb-sm">Nothing in this room. Add a piece below.</div>
      <div v-for="(item, i) in draft.items" :key="i" class="row items-center q-col-gutter-xs q-mb-xs item-row">
        <q-select
          class="col-12 col-sm-3" :model-value="item.type" :options="typeOptions" label="Piece"
          outlined dense emit-value map-options options-dense
          @update:model-value="(t: string) => patch(i, { type: t })"
        />
        <q-input
          class="col-12 col-sm-3" :model-value="item.name ?? ''" label="Name (optional)" outlined dense
          @update:model-value="(v: string | number | null) => patch(i, { name: String(v ?? '').trim() || undefined })"
        />
        <q-select
          class="col" :model-value="item.model_id ?? null" :options="modelOptions" label="Photo model"
          :display-value="modelName(item.model_id) || 'Drawn piece'"
          outlined dense emit-value map-options clearable options-dense
          @update:model-value="(v: number | null) => patch(i, { model_id: v ?? undefined })"
        />
        <q-input
          class="col-auto count" type="number" :model-value="item.count ?? 1" label="How many" outlined dense
          :min="1" :max="12" @update:model-value="(v: string | number | null) => patch(i, { count: clampCount(v) })"
        />
        <div class="col-auto">
          <label class="color-pick" :title="item.color ? `Colour ${item.color}` : 'Its own colour'">
            <input
              type="color" :value="item.color || '#b0a89c'" :aria-label="`Colour of the ${item.type}`"
              @input="(e: Event) => patch(i, { color: (e.target as HTMLInputElement).value })"
            >
          </label>
          <q-btn
            v-if="item.color" flat round dense size="sm" icon="format_color_reset" aria-label="Its own colour"
            @click="patch(i, { color: undefined })"
          />
        </div>
        <div class="col-auto">
          <q-btn flat round dense icon="delete" color="negative" :aria-label="`Remove ${item.type}`" @click="removeItem(i)" />
        </div>
      </div>

      <div class="row items-center q-gutter-sm q-mt-xs">
        <q-select
          :model-value="null" :options="addOptions" label="+ Add a piece" outlined dense use-input input-debounce="0"
          emit-value map-options options-dense style="min-width: 220px" @filter="filterAdd"
          @update:model-value="addItem"
        />
        <q-space />
        <q-btn
          v-if="!room.auto" flat dense no-caps icon="restart_alt" label="Back to automatic" :disable="busy"
          @click="reset"
        />
        <q-btn flat dense no-caps label="Undo changes" :disable="!dirty || busy" @click="startDraft" />
        <q-btn color="primary" dense icon="save" label="Save" :loading="busy" :disable="!dirty" @click="save" />
      </div>
      <div class="text-caption text-grey-6 q-mt-xs">
        Saved on this house only, without a new floor plan version. "Back to automatic" lets the house furnish the room
        by what kind of room it is.
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { apiClient } from 'src/services/api'

// A piece of a room's furniture (vr_furniture items); fields this editor doesn't show
// (x, z, rotation, place, seats…) are kept as they are.
export interface FurnitureItem {
  type: string
  name?: string
  count?: number
  color?: string
  model_id?: number
  style?: string
  [key: string]: unknown
}
// A room as GET /projects/{id}/furniture returns it (floor_plan_service.room_furniture).
export interface RoomFurnitureRoom {
  name: string
  kind: string
  level: number
  items: FurnitureItem[]
  auto: boolean
  style: string | null
  kitchen_style: string | null
}
interface Draft { items: FurnitureItem[]; style: string | null; kitchen_style: string | null }

const props = defineProps<{ projectId: number; version?: number; refresh?: number }>()
const emit = defineEmits<{ changed: [] }>()

const rooms = ref<RoomFurnitureRoom[]>([])
const pieceTypes = ref<string[]>([])
const roomStyles = ref<{ name: string; room_type: string }[]>([])
const kitchenStyles = ref<string[]>([])
const models = ref<{ id: number; name: string; status: string }[]>([])
const roomName = ref<string | null>(null)
const draft = ref<Draft | null>(null)
const busy = ref(false)
const error = ref('')
const addFilter = ref('')

const label = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)
const room = computed(() => rooms.value.find(r => r.name === roomName.value) ?? null)
const roomOptions = computed(() => rooms.value.map(r => ({
  label: r.name + (rooms.value.some(o => o.level) ? ` (floor ${r.level + 1})` : ''), value: r.name
})))
const typeOptions = computed(() => pieceTypes.value.map(t => ({ label: label(t), value: t })))
const addOptions = computed(() => {
  const f = addFilter.value.toLowerCase()
  return typeOptions.value.filter(o => !f || o.value.includes(f))
})
// Styles made for this kind of room first.
const ROOM_TYPE_OF: Record<string, string> = {
  living: 'living', media: 'living', sunroom: 'living', dining: 'dining', primary: 'bedroom', bedroom: 'bedroom',
  kids: 'bedroom', office: 'office', bathroom: 'bathroom', powder: 'bathroom'
}
const roomStyleOptions = computed(() => {
  const want = ROOM_TYPE_OF[room.value?.kind ?? ''] ?? ''
  const name = room.value?.name.toLowerCase() ?? ''
  const fits = (t: string) => t === want || (t === 'family' && name.includes('family'))
  return [...roomStyles.value].sort((a, b) => Number(fits(b.room_type)) - Number(fits(a.room_type)))
    .map(s => ({ label: `${s.name} (${s.room_type})`, value: s.name }))
})
const modelOptions = computed(() => models.value.filter(m => m.status === 'ready').map(m => ({ label: m.name, value: m.id })))
const modelName = (id?: number | null) => (id == null ? '' : models.value.find(m => m.id === id)?.name ?? `Model ${id}`)

const snapshot = (r: RoomFurnitureRoom): Draft =>
  JSON.parse(JSON.stringify({ items: r.items, style: r.style, kitchen_style: r.kitchen_style }))
const dirty = computed(() => !!room.value && !!draft.value &&
  JSON.stringify(draft.value) !== JSON.stringify(snapshot(room.value)))

const clampCount = (v: string | number | null) => {
  const n = Math.round(Number(v))
  return Number.isFinite(n) ? Math.min(12, Math.max(1, n)) : 1
}
const errorMessage = (err: unknown, fallback: string) => {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = e.response?.data?.detail
  return typeof detail === 'string' ? detail : e.message || fallback
}

function startDraft() {
  draft.value = room.value ? snapshot(room.value) : null
}

/** Change one field of item ``i``; ``undefined`` takes the field off. */
function patch(i: number, change: Partial<FurnitureItem>) {
  if (!draft.value) return
  const item = { ...draft.value.items[i], ...change }
  for (const [k, v] of Object.entries(change)) if (v === undefined) delete item[k]
  if (item.count === 1) delete item.count
  draft.value.items = draft.value.items.map((it, k) => (k === i ? item : it))
}
function addItem(type: string | null) {
  if (!draft.value || !type) return
  draft.value.items = [...draft.value.items, { type }]
  addFilter.value = ''
}
function removeItem(i: number) {
  if (draft.value) draft.value.items = draft.value.items.filter((_, k) => k !== i)
}
function filterAdd(text: string, update: (fn: () => void) => void) {
  update(() => { addFilter.value = text.toLowerCase() })
}

async function load() {
  error.value = ''
  try {
    const [{ data }, lib] = await Promise.all([
      apiClient.client.get(`/projects/${props.projectId}/furniture`),
      apiClient.client.get('/furniture/models').catch(() => ({ data: { models: [] } }))
    ])
    rooms.value = data.rooms ?? []
    pieceTypes.value = data.piece_types ?? []
    roomStyles.value = data.room_styles ?? []
    kitchenStyles.value = data.kitchen_styles ?? []
    models.value = lib.data?.models ?? []
    if (!rooms.value.some(r => r.name === roomName.value)) roomName.value = rooms.value[0]?.name ?? null
    startDraft()
  } catch (err) {
    rooms.value = []
    error.value = errorMessage(err, 'Could not load the furniture')
  }
}

async function send(body: Record<string, unknown>) {
  busy.value = true
  error.value = ''
  try {
    const { data } = await apiClient.client.put(`/projects/${props.projectId}/furniture/room`, body)
    rooms.value = rooms.value.map(r => (r.name === data.room.name ? data.room : r))
    startDraft()
    emit('changed')
  } catch (err) {
    error.value = errorMessage(err, 'Could not save the furniture')
  } finally {
    busy.value = false
  }
}

async function save() {
  if (!room.value || !draft.value) return
  const body: Record<string, unknown> = { room: room.value.name, items: draft.value.items }
  // Only what changed, so a style already on the room doesn't add its items back.
  if ((draft.value.style ?? null) !== room.value.style) body.style = draft.value.style ?? ''
  if ((draft.value.kitchen_style ?? null) !== room.value.kitchen_style) body.kitchen_style = draft.value.kitchen_style ?? ''
  await send(body)
}

async function reset() {
  if (room.value) await send({ room: room.value.name, reset: true })
}

watch(roomName, startDraft)
watch(() => [props.projectId, props.version, props.refresh], load, { immediate: true })
defineExpose({ load, save, reset, patch, addItem, removeItem, draft, roomName, rooms, dirty })
</script>

<style scoped>
.count { width: 96px; }
.color-pick { display: inline-flex; align-items: center; vertical-align: middle; }
.color-pick input[type='color'] { width: 34px; height: 30px; border: none; background: none; cursor: pointer; padding: 0; }
</style>
