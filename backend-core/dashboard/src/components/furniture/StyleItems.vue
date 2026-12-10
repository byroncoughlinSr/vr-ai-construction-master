<template>
  <div class="style-items">
    <div class="text-overline text-grey-7">{{ title }}</div>
    <div class="text-caption text-grey-6 q-mb-sm">
      Pick everything rooms in this style should have, as many as you like. Each item is drawn, or uses your own
      photo model. A room the style is put on gets the items it doesn't have yet; you can still add or remove
      pieces in each house afterwards.
    </div>

    <div v-if="!modelValue.length" class="text-caption text-grey-6 q-mb-sm">No items yet. Add one below.</div>

    <div v-for="(item, i) in modelValue" :key="item.type" class="row items-center q-col-gutter-xs q-mb-xs item-row">
      <q-select
        class="col-12 col-sm-4" :model-value="item.type" :options="typeOptions(item.type)" label="Item"
        outlined dense emit-value map-options options-dense
        @update:model-value="(t: string) => change(i, { type: t })"
      />
      <q-select
        class="col" :model-value="item.model_id" :options="modelOptions" label="Photo model"
        :display-value="modelName(item.model_id) || 'Drawn piece'"
        outlined dense emit-value map-options clearable options-dense
        @update:model-value="(v: number | null) => change(i, { model_id: v ?? null })"
      />
      <q-input
        class="col-auto count" type="number" :model-value="item.count" label="How many" outlined dense
        :min="1" :max="MAX_COUNT"
        @update:model-value="(v: string | number | null) => change(i, { count: clampCount(v) })"
      />
      <div class="col-auto">
        <q-btn flat round dense icon="delete" color="negative" :aria-label="`Remove ${label(item.type)}`" @click="remove(i)" />
      </div>
    </div>

    <q-btn flat dense no-caps color="primary" icon="add" label="Add item" class="q-mt-xs" :disable="!unused.length">
      <q-menu anchor="bottom left" self="top left" max-height="320px">
        <q-list dense style="min-width: 220px">
          <q-item v-for="t in unused" :key="t" v-close-popup clickable @click="add(t)">
            <q-item-section>{{ label(t) }}</q-item-section>
          </q-item>
        </q-list>
      </q-menu>
    </q-btn>
    <div v-if="!modelOptions.length" class="text-caption text-grey-6">
      Make a 3D model from a photo above to use your own furniture for an item.
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

// One item of a saved style (vr_furniture.clean_style_items): a piece type, the photo
// model it is drawn as (null: the drawn piece) and how many a room gets.
export interface StyleItem {
  type: string
  model_id: number | null
  count: number
}

const MAX_COUNT = 12

const props = withDefaults(defineProps<{
  modelValue: StyleItem[]
  choices: string[]
  models: { id: number; name: string; status: string }[]
  title?: string
}>(), { title: 'Items' })
const emit = defineEmits<{ 'update:modelValue': [items: StyleItem[]] }>()

/** `t` with a capital first letter. */
const label = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)
const modelOptions = computed(() =>
  props.models.filter(m => m.status === 'ready').map(m => ({ label: m.name, value: m.id }))
)
/** The name of model `id`, or '' for none. */
const modelName = (id: number | null) => (id == null ? '' : props.models.find(m => m.id === id)?.name ?? `Model ${id}`)
const taken = computed(() => new Set(props.modelValue.map(i => i.type)))
const unused = computed(() => props.choices.filter(t => !taken.value.has(t)))
/** The piece types a row of type `own` may switch to: its own and those no other row has (one row per type). */
const typeOptions = (own: string) =>
  props.choices.filter(t => t === own || !taken.value.has(t)).map(t => ({ label: label(t), value: t }))

/** A count from the input, 1–MAX_COUNT. */
const clampCount = (v: string | number | null) => {
  const n = Math.round(Number(v))
  return Number.isFinite(n) ? Math.min(MAX_COUNT, Math.max(1, n)) : 1
}

/** Change row `i` by `patch`. */
function change(i: number, patch: Partial<StyleItem>) {
  emit('update:modelValue', props.modelValue.map((item, k) => (k === i ? { ...item, ...patch } : item)))
}
/** Add a row for piece `type`. */
function add(type: string) {
  emit('update:modelValue', [...props.modelValue, { type, model_id: null, count: 1 }])
}
/** Remove row `i`. */
function remove(i: number) {
  emit('update:modelValue', props.modelValue.filter((_, k) => k !== i))
}

defineExpose({ add, remove, change })
</script>

<style scoped>
.count { width: 96px; }
</style>
