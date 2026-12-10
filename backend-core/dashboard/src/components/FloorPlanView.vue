<template>
  <q-card>
    <q-card-section class="row items-center">
      <div class="col">
        <div class="text-h6">
          Floor Plan
          <span v-if="floorPlan" class="text-subtitle1 text-grey-8">
            — {{ floorPlan.name }}
            <q-badge color="primary" class="q-ml-xs">v{{ floorPlan.version }}</q-badge>
          </span>
        </div>
        <div class="text-caption text-grey-7">
          Layout sent to the headset — doorways show how rooms connect
        </div>
      </div>
      <q-btn
        v-if="floorPlan && !editing"
        flat round icon="edit" :disable="loading || saving" @click="startEditing"
      >
        <q-tooltip>Edit floor plan</q-tooltip>
      </q-btn>
      <q-btn
        v-if="floorPlan && !editing"
        flat round icon="history" :disable="loading || saving" @click="toggleHistory"
      >
        <q-tooltip>Version history</q-tooltip>
      </q-btn>
      <q-btn flat round icon="refresh" :loading="loading" :disable="!projectId || editing" @click="load">
        <q-tooltip>Reload floor plan</q-tooltip>
      </q-btn>
    </q-card-section>

    <q-card-section>
      <div v-if="loading" class="flex flex-center q-pa-lg">
        <q-spinner size="40px" color="primary" />
      </div>
      <q-banner v-else-if="error" class="bg-negative text-white" dense>{{ error }}</q-banner>
      <div v-else-if="!rooms.length" class="text-center text-grey-6 q-pa-md">
        <q-icon name="home" size="48px" />
        <div class="q-mt-sm">No rooms in this project yet</div>
      </div>

      <template v-else>
        <q-banner v-if="saveError" class="bg-negative text-white q-mb-sm" dense>{{ saveError }}</q-banner>
        <q-btn-toggle
          v-if="levels.length > 1" v-model="level" class="q-mb-sm" no-caps rounded unelevated toggle-color="primary"
          :options="levels.map(n => ({ label: n === 0 ? 'Ground floor' : `Floor ${n + 1}`, value: n }))"
          aria-label="Which floor to show"
        />

        <div class="row q-col-gutter-md">
          <div :class="editing ? 'col-12 col-md-6' : 'col-12'">
            <svg
              class="floor-plan"
              :viewBox="viewBox"
              role="img"
              :aria-label="`Floor plan with ${rooms.length} rooms`"
            >
              <!-- Open (outdoor) parts of the footprint: an L/U/T-shaped house -->
              <g v-for="(area, i) in openAreas" :key="`o${i}`">
                <rect
                  :x="area.bounds.x0"
                  :y="svgY(area.bounds.z1)"
                  :width="area.bounds.x1 - area.bounds.x0"
                  :height="area.bounds.z1 - area.bounds.z0"
                  fill="#F1F8E9"
                  stroke="#AED581"
                  stroke-width="0.06"
                  stroke-dasharray="0.3 0.2"
                />
                <text
                  :x="(area.bounds.x0 + area.bounds.x1) / 2"
                  :y="svgY((area.bounds.z0 + area.bounds.z1) / 2) + 0.15"
                  text-anchor="middle"
                  class="open-name"
                >Outside</text>
              </g>

              <!-- Yard: plants, paths, patios and fences, seen from above -->
              <g v-for="(part, i) in landscape" :key="`l${i}`" :transform="partTransform(part)">
                <ellipse
                  v-if="part.shape === 'sphere'"
                  :rx="part.size.x / 2" :ry="part.size.z / 2" :fill="rgb(part.color)"
                />
                <rect
                  v-else
                  :x="-part.size.x / 2" :y="-part.size.z / 2"
                  :width="part.size.x" :height="part.size.z" :fill="rgb(part.color)"
                />
              </g>

              <!-- Plants (vr_plants.py): hedges as their line, the rest by their spread -->
              <template v-for="(plant, i) in plantsToDraw">
                <line
                  v-if="plant.line"
                  :key="`h${i}`"
                  class="hedge"
                  :x1="plant.line.from.x" :y1="svgY(plant.line.from.z)"
                  :x2="plant.line.to.x" :y2="svgY(plant.line.to.z)"
                  :stroke="rgb(plant.color)" :stroke-width="plant.line.width" stroke-linecap="round"
                />
                <circle
                  v-else
                  :key="`p${i}`"
                  class="plant"
                  :cx="plant.position.x" :cy="svgY(plant.position.z)" :r="plant.scale.x / 2"
                  :fill="rgb(plant.color)" stroke="rgba(0,0,0,0.25)" stroke-width="0.04"
                ><title>{{ plant.name ?? '' }}</title></circle>
              </template>
              <!-- Plants drawn with a 3D model made from a photo -->
              <circle
                v-for="(model, i) in plantModels" :key="`m${i}`"
                class="plant-model"
                :cx="model.position.x" :cy="svgY(model.position.z)" :r="model.width / 2"
                fill="#C8E6C9" stroke="#2E7D32" stroke-width="0.06" stroke-dasharray="0.15 0.1"
              ><title>{{ model.name }} (from a photo)</title></circle>

              <!-- Bay window bump-outs -->
              <polygon
                v-for="room in baysToDraw" :key="`bay${room.id}`"
                :points="bayPoints(room)"
                :fill="roomColor(room.name)"
                stroke="#37474F"
                :stroke-width="WALL"
                stroke-linejoin="miter"
              />

              <!-- Rooms -->
              <rect
                v-for="room in rooms" :key="room.id"
                :x="room.bounds.x0"
                :y="svgY(room.bounds.z1)"
                :width="room.bounds.x1 - room.bounds.x0"
                :height="room.bounds.z1 - room.bounds.z0"
                :fill="roomColor(room.name)"
                stroke="#37474F"
                :stroke-width="WALL"
              />

              <!-- Paint (vr_paint.py): a band along the inside of each painted wall -->
              <g v-for="room in paintedRooms" :key="`p${room.id}`">
                <line
                  v-for="band in paintBands(room)" :key="band.side" v-bind="band.line"
                  :stroke="band.color" :stroke-width="PAINT_BAND" stroke-linecap="square"
                ><title>{{ room.name }}: {{ band.side }} wall {{ band.color }}</title></line>
              </g>

              <!-- Furniture (vr_furniture.py), seen from above; rugs first, under the rest -->
              <polygon
                v-for="(piece, i) in furnitureToDraw" :key="`f${i}`"
                class="furniture"
                :class="{ rug: piece.type === 'rug', 'furniture-model': piece.model_id }"
                :points="outlinePoints(piece)"
                :fill="rgb(piece.color)"
                :stroke="piece.model_id ? '#6A1B9A' : 'rgba(0,0,0,0.45)'"
                stroke-width="0.03"
                :stroke-dasharray="piece.model_id ? '0.12 0.08' : undefined"
              ><title>{{ piece.name ?? words(piece.type) }}{{ piece.model_id ? ' (from a photo)' : '' }}</title></polygon>

              <!-- Room names over the furniture -->
              <g v-for="room in rooms" :key="`t${room.id}`">
                <text
                  :x="(room.bounds.x0 + room.bounds.x1) / 2"
                  :y="svgY((room.bounds.z0 + room.bounds.z1) / 2) - 0.1"
                  text-anchor="middle"
                  class="room-name"
                >{{ room.name }}</text>
                <text
                  :x="(room.bounds.x0 + room.bounds.x1) / 2"
                  :y="svgY((room.bounds.z0 + room.bounds.z1) / 2) + 0.4"
                  text-anchor="middle"
                  class="room-size"
                >{{ feet(room.dimensions.length) }} × {{ feet(room.dimensions.width) }} ft</text>
              </g>

              <!-- Walls taken out between open rooms: a dashed line where the wall was -->
              <g v-for="(o, i) in openWalls" :key="`ow${i}`">
                <line v-bind="wallLine(o)" stroke="#FAFAFA" :stroke-width="WALL * 1.1" />
                <line v-bind="wallLine(o)" stroke="#90A4AE" stroke-width="0.05" stroke-dasharray="0.25 0.2" />
              </g>

              <!-- Windows: glazing line over the wall -->
              <g v-for="w in windows" :key="`w${w.id}`">
                <line v-bind="span(w)" stroke="#FFFFFF" :stroke-width="WALL * 1.4" />
                <line v-bind="span(w)" stroke="#4FC3F7" :stroke-width="WALL * 0.6" />
              </g>

              <!-- Doors: a gap in the wall with jamb ticks; doors to the yard in green,
                   with the glass drawn in for a sliding glass or French door -->
              <g v-for="d in doors" :key="`d${d.id}`" :class="{ 'patio-door': d.door_type === 'patio' }">
                <line v-bind="span(d)" stroke="#FFFFFF" :stroke-width="WALL * 1.6" />
                <line
                  v-if="d.door_type === 'patio' && d.style !== 'hinged'"
                  v-bind="span(d)" stroke="#4FC3F7" :stroke-width="WALL * 0.4"
                />
                <line
                  v-for="(tick, i) in jambs(d)" :key="i" v-bind="tick"
                  :stroke="d.door_type === 'patio' ? '#2E7D32' : '#6D4C41'" :stroke-width="0.06"
                />
              </g>

              <!-- Entry marker -->
              <g v-if="frontDoor">
                <text
                  :x="frontDoor.position.x"
                  :y="svgY(frontDoor.position.z) + 0.75"
                  text-anchor="middle"
                  class="entry"
                >▲ Entry</text>
              </g>
            </svg>

            <div class="row q-gutter-md text-caption text-grey-7 q-mt-sm">
              <span>{{ rooms.length }} rooms</span>
              <span>{{ interiorDoorCount }} doorways</span>
              <span v-if="patioDoors.length">{{ patioDoors.length }} to the yard</span>
              <span>{{ windows.length }} windows</span>
              <span><span class="swatch" style="background:#4FC3F7" /> window</span>
              <span><span class="swatch" style="background:#6D4C41" /> doorway</span>
              <span v-if="patioDoors.length"><span class="swatch" style="background:#2E7D32" /> door to the yard</span>
              <span v-if="openWalls.length"><span class="swatch" style="background:#90A4AE" /> open (no wall)</span>
            </div>
            <!-- Requested doors / bay windows that did not fit -->
            <div v-for="(note, i) in notes" :key="`n${i}`" class="text-caption text-orange-9 plan-note">
              ⚠ {{ note }}
            </div>

            <!-- The outside, as the AI last described it -->
            <div v-if="exterior" class="row q-gutter-md text-caption text-grey-8 q-mt-xs exterior-summary">
              <span v-if="exterior.roof">
                <span class="swatch" :style="{ background: exterior.roof.color }" />
                {{ words(exterior.roof.style) }} roof, {{ words(exterior.roof.material) }}
              </span>
              <span v-if="exterior.walls">
                <span class="swatch" :style="{ background: exterior.walls.color }" />
                {{ words(exterior.walls.material) }} walls
              </span>
              <span v-if="exterior.landscape?.length">{{ landscapeSummary }}</span>
            </div>
            <div v-if="furniture.length" class="text-caption text-grey-8 q-mt-xs furniture-summary">
              🛋 {{ furnitureSummary }}
            </div>

            <div v-if="floorPlan?.image_url" class="q-mt-md">
              <div class="text-caption text-grey-7 q-mb-xs">Accepted rendering</div>
              <img :src="fileUrl(floorPlan.image_url)" alt="Rendering of the house" class="rendering" />
            </div>

            <!-- Describe a change: the AI revises the plan -->
            <div v-if="floorPlan && !editing" class="row items-start q-gutter-sm q-mt-md">
              <q-input
                v-model="instruction"
                class="col"
                dense outlined
                label="Describe a change (e.g. make the kitchen bigger, tile roof, palm trees out front)"
                :disable="saving"
                @keyup.enter="refine"
              />
              <q-btn
                color="primary" icon="auto_fix_high" label="Apply"
                :loading="saving" :disable="!instruction.trim()" @click="refine"
              />
            </div>

            <!-- Each room's pieces, edited here and saved on this house in place -->
            <RoomFurniture
              v-if="floorPlan && !editing && projectId" class="q-mt-lg"
              :project-id="projectId" :version="floorPlan.version" :refresh="furnitureRefresh"
              @changed="redraw"
            />
          </div>

          <!-- Editor -->
          <div v-if="editing && draft" class="col-12 col-md-6 editor">
            <q-input v-model="draft.name" dense outlined label="House name" class="q-mb-sm" />

            <template v-if="!rectLayout">
              <div class="text-subtitle2 q-mt-sm">Footprint (ft)</div>
              <div class="row q-gutter-sm q-mb-sm">
                <q-input
                  v-model.number="draft.layout.length" type="number" dense outlined
                  class="col" label="Length (left to right)" min="8"
                />
                <q-input
                  v-model.number="draft.layout.width" type="number" dense outlined
                  class="col" label="Depth (front to back)" min="8"
                />
              </div>
            </template>
            <q-select
              v-model="draft.layout.entry" :options="draftRoomNames" dense outlined
              label="Front door opens into" class="q-mb-md"
            />

            <template v-if="rectLayout">
              <div class="text-subtitle2">Rooms (ft)</div>
              <div class="text-caption text-grey-7 q-mb-xs">
                Each room's left edge (x) and front edge (z, from the street), then its size.
                Rooms must not overlap; space no room covers is outside.
                Upstairs rooms use the same x and z as the ground floor; a room named "Stairs"
                under them gets the flight up.
              </div>
              <div
                v-for="(rect, i) in draft.layout.rects" :key="`rect${i}`"
                class="row items-center no-wrap q-gutter-xs q-mb-xs"
              >
                <q-input
                  :model-value="rect.room" dense borderless class="col"
                  :aria-label="`Name of room ${i + 1}`"
                  @update:model-value="name => renameRoom(rect, String(name ?? ''))"
                />
                <q-select
                  :model-value="rect.level ?? 0" :options="FLOORS" emit-value map-options
                  dense outlined style="width: 120px" :aria-label="`Floor of ${rect.room}`"
                  @update:model-value="n => setFloor(rect, n)"
                />
                <q-input
                  v-model.number="rect.x" type="number" dense outlined style="width: 76px"
                  prefix="x" step="0.5" :aria-label="`Left edge of ${rect.room}`"
                />
                <q-input
                  v-model.number="rect.z" type="number" dense outlined style="width: 76px"
                  prefix="z" step="0.5" :aria-label="`Front edge of ${rect.room}`"
                />
                <q-input
                  v-model.number="rect.length" type="number" dense outlined style="width: 92px"
                  suffix="wide" min="1" step="0.5" :aria-label="`Width of ${rect.room}`"
                />
                <q-input
                  v-model.number="rect.width" type="number" dense outlined style="width: 92px"
                  suffix="deep" min="1" step="0.5" :aria-label="`Depth of ${rect.room}`"
                />
                <q-btn
                  flat dense round size="sm" icon="delete"
                  :disable="draft.rooms.length <= 1" @click="removeRect(rect)"
                >
                  <q-tooltip>Remove this room (its space becomes outside)</q-tooltip>
                </q-btn>
              </div>
              <q-btn flat dense icon="add" label="Add room" class="q-mb-sm" @click="addRect" />
            </template>
            <template v-else>
            <div class="text-subtitle2">Room sizes (ft)</div>
            <div class="text-caption text-grey-7 q-mb-xs">
              Sizes within a group are scaled to fill it, so they don't have to add up exactly.
            </div>
            <div
              v-for="(row, i) in partRows" :key="i"
              class="row items-center q-mb-xs" :style="{ paddingLeft: `${row.depth * 16}px` }"
            >
              <div class="col">
                <q-input
                  v-if="row.part.room !== undefined"
                  :model-value="row.part.room" dense borderless
                  :aria-label="`Name of room ${i + 1}`"
                  @update:model-value="name => renameRoom(row.part, String(name ?? ''))"
                />
                <span v-else-if="row.part.open" class="text-green-8">Outside (open area)</span>
                <span v-else class="text-grey-8">
                  {{ row.part.split === 'x' ? 'Side-by-side group' : 'Front-to-back group' }}
                </span>
              </div>
              <q-btn
                v-if="row.part.room !== undefined || row.part.open"
                flat dense round size="sm" class="q-mr-xs"
                :icon="row.part.open ? 'meeting_room' : 'park'"
                :disable="row.part.room !== undefined && draft.rooms.length <= 1"
                @click="row.part.open ? makeRoom(row.part) : makeOpen(row.part)"
              >
                <q-tooltip>{{ row.part.open ? 'Make this a room' : 'Make this outside (changes the house shape)' }}</q-tooltip>
              </q-btn>
              <q-input
                v-model.number="row.part.size" type="number" dense outlined style="width: 90px"
                :suffix="row.axis === 'x' ? 'wide' : 'deep'" min="1"
              />
            </div>
            </template>

            <div class="text-subtitle2 q-mt-md">Doorways</div>
            <div v-for="(room, i) in draft.rooms" :key="i" class="q-mb-xs">
              <q-select
                :model-value="room.connects_to ?? []"
                :options="draftRoomNames.filter(n => n !== room.name)"
                :label="room.name" multiple use-chips dense outlined
                @update:model-value="names => setConnections(room.name, names as string[])"
              />
            </div>

            <div class="text-subtitle2 q-mt-md">Bay windows</div>
            <div class="text-caption text-grey-7 q-mb-xs">
              Only on an outside wall; sizes in feet. A bay replaces the room's ordinary window.
            </div>
            <div v-for="(room, i) in draft.rooms" :key="`bay${i}`" class="row items-center q-gutter-xs q-mb-xs">
              <div class="ellipsis" style="width: 120px">{{ room.name }}</div>
              <q-select
                :model-value="room.bay_window?.side ?? 'none'"
                :options="BAY_SIDES" emit-value map-options dense outlined style="width: 90px"
                :aria-label="`Bay window side for ${room.name}`"
                @update:model-value="side => setBaySide(room, side)"
              />
              <template v-if="room.bay_window">
                <q-select
                  v-model="room.bay_window.style" :options="BAY_STYLES"
                  emit-value map-options dense outlined style="width: 95px"
                />
                <q-input
                  v-model.number="room.bay_window.width" type="number" dense outlined
                  style="width: 120px" suffix="ft wide" min="4" step="0.5"
                  :aria-label="`Bay window width for ${room.name}`"
                />
                <q-input
                  v-model.number="room.bay_window.depth" type="number" dense outlined
                  style="width: 120px" suffix="ft deep" min="1" max="6" step="0.5"
                  :aria-label="`Bay window depth for ${room.name}`"
                />
              </template>
            </div>

            <div class="text-subtitle2 q-mt-md">Paint</div>
            <div class="text-caption text-grey-7 q-mb-xs">
              Each room is painted on its own side of a wall, so rooms side by side can differ.
              Unpainted walls and ceilings are white.
            </div>
            <div v-for="(room, i) in draft.rooms" :key="`paint${i}`" class="row items-center q-gutter-xs q-mb-xs">
              <div class="ellipsis" style="width: 120px">{{ room.name }}</div>
              <template v-for="field in PAINT_FIELDS" :key="field.key">
                <label class="paint-pick">
                  <input
                    type="color" :value="paintValue(room, field.key)"
                    :aria-label="`${field.label} colour for ${room.name}`"
                    @input="e => (room[field.key] = (e.target as HTMLInputElement).value)"
                  >
                  {{ field.label }}
                </label>
                <q-btn
                  v-if="room[field.key]" flat dense round size="xs" icon="close"
                  :aria-label="`Clear the ${field.label.toLowerCase()} colour of ${room.name}`"
                  @click="delete room[field.key]"
                ><q-tooltip>Back to white</q-tooltip></q-btn>
              </template>
              <q-select
                :model-value="room.accent_wall?.side ?? 'none'"
                :options="BAY_SIDES" emit-value map-options dense outlined style="width: 90px"
                label="Accent" :aria-label="`Accent wall side for ${room.name}`"
                @update:model-value="side => setAccentSide(room, side)"
              />
              <input
                v-if="room.accent_wall" v-model="room.accent_wall.color" type="color"
                class="paint-swatch" :aria-label="`Accent wall colour for ${room.name}`"
              >
            </div>

            <div class="row q-gutter-sm q-mt-md">
              <q-btn color="primary" icon="save" label="Save as new version" :loading="saving" @click="saveDraft" />
              <q-btn flat label="Cancel" :disable="saving" @click="cancelEditing" />
            </div>
          </div>
        </div>

        <!-- Version history -->
        <q-list v-if="showHistory && !editing" bordered separator class="q-mt-md">
          <q-item-label header>Versions</q-item-label>
          <q-item v-for="v in history" :key="v.id">
            <q-item-section avatar>
              <q-badge :color="v.version === floorPlan?.version ? 'primary' : 'grey'">v{{ v.version }}</q-badge>
            </q-item-section>
            <q-item-section>
              <q-item-label>{{ v.name }} — {{ v.change_type }}</q-item-label>
              <q-item-label caption lines="2">{{ v.change_note || '' }}</q-item-label>
            </q-item-section>
            <q-item-section side>
              <q-btn
                v-if="v.version !== floorPlan?.version"
                flat dense label="Restore" :loading="saving" @click="restore(v)"
              />
            </q-item-section>
          </q-item>
        </q-list>
      </template>
    </q-card-section>
  </q-card>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { apiClient } from 'src/services/api'
import { errorMessage } from 'src/utils/errors'
import { fileUrl } from 'src/utils/files'
import RoomFurniture from './furniture/RoomFurniture.vue'

interface Point { x: number; y: number; z: number }
interface Bounds { x0: number; x1: number; z0: number; z1: number }
type Side = 'front' | 'back' | 'left' | 'right'
interface PlanRoom {
  id: number
  name: string
  bounds: Bounds
  dimensions: { length: number; width: number; height: number }
  connects_to?: number[]
  bay_window?: { outline: { x: number; z: number }[] } | null
  // Hex colours as built (vr_paint.py), or null when nothing is painted.
  paint?: { walls: string | null; accent: { side: Side; color: string } | null; ceiling: string | null } | null
}
// The outside of the house (vr_exterior.py): parts in metres, the spec in feet.
interface ExteriorPart {
  shape: 'box' | 'sphere'
  center: Point
  size: Point
  yaw: number
  color: { r: number; g: number; b: number }
  kind: string
}
// A plant: a shared mesh at a position and size, or one baked mesh (beds, hedges).
interface ExteriorPlant {
  mesh: string
  position: Point
  scale: Point
  color: { r: number; g: number; b: number }
  name?: string
  baked?: boolean
  line?: { from: { x: number; z: number }; to: { x: number; z: number }; width: number }
}
// A piece of furniture (vr_furniture.py): its plan outline in metres; model_id when
// it is drawn with a 3D model made from a photo.
interface FurniturePiece {
  type: string
  name?: string
  room: number
  outline: [number, number][]
  color: { r: number; g: number; b: number }
  model_id?: number
}
// A plant drawn with a 3D model made from a photo (plant_model_service.py).
interface ExteriorModel {
  model_id: number
  name: string
  position: Point
  width: number
}
interface ExteriorSpec {
  roof?: { style: string; material: string; color: string }
  walls?: { material: string; color: string }
  landscape?: { type: string; plant?: string }[]
}
interface Opening {
  id: number
  position: Point
  width: number
  rotation: number
  door_type?: string
  // Doors to the yard ("patio"): sliding_glass | french | hinged.
  style?: string
}
// The saved plan (sizes in feet), as GET /projects/{id}/floor-plan returns it.
// A room's rectangle in a rectangle plan (feet; x from the left, z from the street).
interface RectSpec { room: string; x: number; z: number; length: number; width: number; level?: number }
interface LayoutNode {
  // A rectangle plan lists its rooms here instead of splitting a footprint.
  rects?: RectSpec[]
  notes?: string[]
  size?: number
  room?: string
  // An outdoor part of the footprint (gives the house an L/U/T shape).
  open?: boolean
  split?: 'x' | 'z'
  parts?: LayoutNode[]
  length?: number
  width?: number
  entry?: string
}
interface BayWindowSpec {
  side: 'front' | 'back' | 'left' | 'right'
  style?: 'angled' | 'box'
  width?: number
  depth?: number
}
// A wall taken out between two open rooms ("open_to").
interface OpenWall { rooms: number[]; start: Point; end: Point }
interface PlanRoomSpec {
  name: string
  connects_to?: string[]
  no_door_to?: string[]
  open_to?: string[]
  bay_window?: BayWindowSpec
  wall_color?: string
  ceiling_color?: string
  accent_wall?: { side: Side; color: string }
  [key: string]: unknown
}
interface FloorPlan {
  id: number
  version: number
  name: string
  layout: LayoutNode | null
  rooms: PlanRoomSpec[]
  change_type: string
  change_note: string | null
  image_url: string | null
}
interface Draft {
  name: string
  layout: LayoutNode
  rooms: PlanRoomSpec[]
}

const props = defineProps<{ projectId?: number }>()
// The floor plan's name is the house (and project) name. `changed` follows
// every new version (edit, AI change, restore) with its version and note.
const emit = defineEmits<{
  (e: 'renamed', name: string): void
  (e: 'changed', plan: { version: number; change_note: string | null; change_type: string | null }): void
}>()

// Wall stroke width in plan units (metres).
const WALL = 0.2
// Width of the band that shows a painted wall's colour, inside the wall.
const PAINT_BAND = 0.14
const MARGIN = 1.2

const loading = ref(false)
const saving = ref(false)
const error = ref<string | null>(null)
const saveError = ref<string | null>(null)
const rooms = ref<PlanRoom[]>([])
const doors = ref<Opening[]>([])
const windows = ref<Opening[]>([])
const openWalls = ref<OpenWall[]>([])
const notes = ref<string[]>([])
const openAreas = ref<{ bounds: Bounds }[]>([])
const landscape = ref<ExteriorPart[]>([])
const plants = ref<ExteriorPlant[]>([])
const plantModels = ref<ExteriorModel[]>([])
// A flower bed's flowers are shown by the bed itself.
const plantsToDraw = computed(() => plants.value.filter(p => !p.baked || p.line))
const exterior = ref<ExteriorSpec | null>(null)
const furniture = ref<FurniturePiece[]>([])
const furnitureToDraw = computed(() =>
  [...furniture.value].sort((a, b) => Number(b.type === 'rug') - Number(a.type === 'rug')))
const floorPlan = ref<FloorPlan | null>(null)
const history = ref<FloorPlan[]>([])
const showHistory = ref(false)
const editing = ref(false)
const draft = ref<Draft | null>(null)
const instruction = ref('')

const frontDoor = computed(() => doors.value.find(d => d.door_type === 'exterior'))
const patioDoors = computed(() => doors.value.filter(d => d.door_type === 'patio'))
const interiorDoorCount = computed(() => doors.value.filter(d => d.door_type !== 'exterior' && d.door_type !== 'patio').length)

const extent = computed(() => {
  const b = [...rooms.value, ...openAreas.value].map(r => r.bounds)
  for (const room of rooms.value) {
    for (const p of room.bay_window?.outline ?? []) b.push({ x0: p.x, x1: p.x, z0: p.z, z1: p.z })
  }
  for (const p of landscape.value) {
    const r = Math.max(p.size.x, p.size.z) / 2
    b.push({ x0: p.center.x - r, x1: p.center.x + r, z0: p.center.z - r, z1: p.center.z + r })
  }
  for (const p of plantsToDraw.value) {
    if (p.line) {
      const { from, to } = p.line
      b.push({ x0: Math.min(from.x, to.x), x1: Math.max(from.x, to.x), z0: Math.min(from.z, to.z), z1: Math.max(from.z, to.z) })
    } else {
      const r = p.scale.x / 2
      b.push({ x0: p.position.x - r, x1: p.position.x + r, z0: p.position.z - r, z1: p.position.z + r })
    }
  }
  for (const m of plantModels.value) {
    const r = m.width / 2
    b.push({ x0: m.position.x - r, x1: m.position.x + r, z0: m.position.z - r, z1: m.position.z + r })
  }
  return {
    x0: Math.min(...b.map(r => r.x0)),
    x1: Math.max(...b.map(r => r.x1)),
    z0: Math.min(...b.map(r => r.z0)),
    z1: Math.max(...b.map(r => r.z1))
  }
})

/** The SVG y of plan depth `z`: the street side (lowest z, where the entry is) is drawn at the bottom. */
const svgY = (z: number) => extent.value.z1 - z

const viewBox = computed(() => {
  const e = extent.value
  return `${e.x0 - MARGIN} ${-MARGIN} ${e.x1 - e.x0 + 2 * MARGIN} ${e.z1 - e.z0 + 2 * MARGIN}`
})

/** The unit direction of opening `o` from its `rotation` (degrees: 0 along x, 90 along z, an angled bay in between, as on the headset). */
const along = (o: Opening) => {
  const rad = (o.rotation * Math.PI) / 180
  return { dx: Math.cos(rad), dz: Math.sin(rad) }
}

/** A furniture piece's plan outline as SVG polygon points. */
const outlinePoints = (piece: FurniturePiece) =>
  piece.outline.map(([x, z]) => `${x},${svgY(z)}`).join(' ')

const furnitureSummary = computed(() => {
  const counts = new Map<string, number>()
  for (const piece of furniture.value) {
    if (piece.type === 'rug') continue
    const name = words(piece.type)
    counts.set(name, (counts.get(name) ?? 0) + 1)
  }
  const fromPhotos = furniture.value.filter(p => p.model_id).length
  const total = [...counts.values()].reduce((a, b) => a + b, 0)
  const top = [...counts].sort((a, b) => b[1] - a[1]).slice(0, 4)
    .map(([name, n]) => `${n} ${name}${n > 1 && !name.endsWith('s') ? 's' : ''}`)
  return `${total} pieces of furniture` + (top.length ? ` (${top.join(', ')}${counts.size > 4 ? ', …' : ''})` : '') +
    (fromPhotos ? `, ${fromPhotos} from photos` : '')
})

/** The SVG line of open wall `o`. */
const wallLine = (o: OpenWall) => ({ x1: o.start.x, y1: svgY(o.start.z), x2: o.end.x, y2: svgY(o.end.z) })

const baysToDraw = computed(() => rooms.value.filter(r => r.bay_window?.outline?.length))
/** A bay window's outline as SVG polygon points. */
const bayPoints = (room: PlanRoom) =>
  (room.bay_window?.outline ?? []).map(p => `${p.x},${svgY(p.z)}`).join(' ')

const paintedRooms = computed(() => rooms.value.filter(r => r.paint?.walls || r.paint?.accent))
/** One band per painted wall, just inside it: the accent wall in its own colour. */
const paintBands = (room: PlanRoom) => {
  const b = room.bounds
  const i = WALL / 2 + PAINT_BAND / 2
  const lines: Record<Side, { x1: number; y1: number; x2: number; y2: number }> = {
    front: { x1: b.x0 + i, y1: svgY(b.z0 + i), x2: b.x1 - i, y2: svgY(b.z0 + i) },
    back: { x1: b.x0 + i, y1: svgY(b.z1 - i), x2: b.x1 - i, y2: svgY(b.z1 - i) },
    left: { x1: b.x0 + i, y1: svgY(b.z0 + i), x2: b.x0 + i, y2: svgY(b.z1 - i) },
    right: { x1: b.x1 - i, y1: svgY(b.z0 + i), x2: b.x1 - i, y2: svgY(b.z1 - i) }
  }
  const accent = room.paint?.accent
  return (Object.keys(lines) as Side[])
    .map(side => ({ side, line: lines[side], color: accent?.side === side ? accent.color : room.paint?.walls }))
    .filter((band): band is { side: Side; line: typeof band.line; color: string } => !!band.color)
}

/** The ends of opening `o` along its wall, as an SVG line. */
const span = (o: Opening) => {
  const { dx, dz } = along(o)
  const h = o.width / 2
  return {
    x1: o.position.x - dx * h, y1: svgY(o.position.z - dz * h),
    x2: o.position.x + dx * h, y2: svgY(o.position.z + dz * h)
  }
}

/** The two short jamb lines across the wall at each end of door `o`. */
const jambs = (o: Opening) => {
  const { dx, dz } = along(o)
  const h = o.width / 2
  const t = WALL
  return [-1, 1].map(side => {
    const x = o.position.x + dx * h * side
    const z = o.position.z + dz * h * side
    // Across the wall: perpendicular to (dx, dz).
    return { x1: x - dz * t, y1: svgY(z + dx * t), x2: x + dz * t, y2: svgY(z - dx * t) }
  })
}

/** `metres` in whole feet. */
const feet = (metres: number) => Math.round(metres / 0.3048)

/** A geometry colour (`{r, g, b}`, 0–1) as CSS `rgb()`. */
const rgb = (c: ExteriorPart['color']) =>
  `rgb(${Math.round(c.r * 255)}, ${Math.round(c.g * 255)}, ${Math.round(c.b * 255)})`

/** The SVG transform of an exterior part: its centre, and its yaw (which turns x toward +z) negated, since z is drawn flipped. */
const partTransform = (p: ExteriorPart) =>
  `translate(${p.center.x} ${svgY(p.center.z)}) rotate(${-p.yaw})`

/** A key with underscores as spaces. */
const words = (key: string) => key.replace(/_/g, ' ')

const landscapeSummary = computed(() => {
  const counts = new Map<string, number>()
  for (const item of exterior.value?.landscape ?? []) {
    const name = (item.plant || words(item.type)).toLowerCase()
    counts.set(name, (counts.get(name) ?? 0) + 1)
  }
  const fromPhotos = plantModels.value.length
  return [...counts].map(([name, n]) => `${n} ${name}${n > 1 && !name.endsWith('s') ? 's' : ''}`).join(', ') +
    (fromPhotos ? ` (${fromPhotos} from photos)` : '')
})

const ROOM_COLORS: [string[], string][] = [
  [['bed'], '#E3F2FD'],
  [['bath', 'powder', 'laundry'], '#E0F7FA'],
  [['kitchen', 'dining', 'pantry'], '#FFF3E0'],
  [['living', 'family', 'great', 'den', 'office'], '#E8F5E9'],
  [['hall', 'corridor', 'foyer', 'entry'], '#F5F5F5'],
  [['garage'], '#EFEBE9']
]

/** The fill colour for a room, by the kind its name suggests. */
const roomColor = (name: string) => {
  const n = name.toLowerCase()
  return ROOM_COLORS.find(([keys]) => keys.some(k => n.includes(k)))?.[1] ?? '#FAFAFA'
}

// A house of several storeys is drawn a floor at a time (rooms carry their "level").
const loaded = ref<any>(null)
const level = ref(0)
const levels = computed<number[]>(() => (loaded.value?.levels ?? []).map((l: { level: number }) => l.level))

/** Draw `geometry`: the rooms, doors, windows, open walls and furniture of the floor being shown. */
const showGeometry = (geometry: any) => {
  loaded.value = geometry
  if (!levels.value.includes(level.value)) level.value = 0
  const onLevel = (geometry?.rooms ?? []).filter((r: PlanRoom & { level?: number }) => r.bounds && (r.level ?? 0) === level.value)
  const ids = new Set(onLevel.map((r: { id: number }) => r.id))
  /** Whether room `id` is on the floor being shown. */
  const here = (id: number) => ids.has(id)
  /** Whether opening `o` belongs to the floor shown (an opening that names no rooms is on the only floor). */
  const joins = (o: { rooms?: number[] }) => !o.rooms?.length || o.rooms.some(here)
  const ground = level.value === 0
  rooms.value = onLevel
  doors.value = (geometry?.doors ?? []).filter(joins)
  notes.value = geometry?.notes ?? []
  windows.value = (geometry?.windows ?? []).filter((w: { room?: number }) => w.room === undefined || here(w.room))
  openWalls.value = (geometry?.open_walls ?? []).filter(joins)
  openAreas.value = ground ? (geometry?.open_areas ?? []).filter((a: { bounds?: Bounds }) => a.bounds) : []
  // Lowest first, so canopies cover their trunks and tiles their bed.
  landscape.value = ground
    ? ((geometry?.exterior?.parts ?? []) as ExteriorPart[])
      .filter(p => p.kind === 'landscape')
      .sort((a, b) => a.center.y + a.size.y / 2 - (b.center.y + b.size.y / 2))
    : []
  plants.value = ground ? geometry?.exterior?.plants ?? [] : []
  plantModels.value = ground ? geometry?.exterior?.models ?? [] : []
  exterior.value = geometry?.exterior?.spec ?? null
  furniture.value = [...(geometry?.furniture?.pieces ?? []), ...(geometry?.furniture?.models ?? [])]
    .filter((p: { room: number }) => here(p.room))
}
watch(level, () => showGeometry(loaded.value))

// Bumped on every load, so the furniture panel re-reads a change made elsewhere (a typed refine).
const furnitureRefresh = ref(0)

/** Draw the house again after the furniture panel saved a room (the plan itself is unchanged). */
const redraw = async () => {
  try {
    const response = await apiClient.client.get(`/projects/${props.projectId}/generate-vr`)
    showGeometry(response.data?.geometry ?? {})
  } catch (err) {
    error.value = errorMessage(err, 'Failed to load floor plan')
  }
}

/** Load the project's geometry and, when it has one, its editable floor plan. */
const load = async () => {
  if (!props.projectId) return
  furnitureRefresh.value++
  loading.value = true
  error.value = null
  saveError.value = null
  editing.value = false
  showHistory.value = false
  history.value = []
  try {
    const response = await apiClient.client.get(`/projects/${props.projectId}/generate-vr`)
    showGeometry(response.data?.geometry ?? {})
    floorPlan.value = null
    // Projects saved before floor plans existed have none: view only.
    if (response.data?.geometry?.floor_plan) {
      const plan = await apiClient.client.get(`/projects/${props.projectId}/floor-plan`)
      floorPlan.value = plan.data?.rooms ? plan.data : null
    }
  } catch (err) {
    error.value = errorMessage(err, 'Failed to load floor plan')
    rooms.value = []
  } finally {
    loading.value = false
  }
}

// --- Editing -------------------------------------------------------------

/** A deep copy of `value` (plain JSON data). */
function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value))
}

/** Open the editor on a copy of the current plan. */
const startEditing = () => {
  if (!floorPlan.value?.layout) {
    saveError.value = 'This floor plan has no layout to edit; describe a change instead.'
    return
  }
  draft.value = {
    name: floorPlan.value.name,
    layout: clone(floorPlan.value.layout),
    rooms: clone(floorPlan.value.rooms)
  }
  saveError.value = null
  editing.value = true
}

/** Close the editor, dropping the draft. */
const cancelEditing = () => {
  editing.value = false
  draft.value = null
  saveError.value = null
}

const draftRoomNames = computed(() => draft.value?.rooms.map(r => r.name) ?? [])
// Rooms as rectangles (newer plans) rather than a split footprint.
const rectLayout = computed(() => Array.isArray(draft.value?.layout.rects))

// Every part of every split, in drawing order, indented by depth.
const partRows = computed(() => {
  const rows: { part: LayoutNode; axis: 'x' | 'z'; depth: number }[] = []
  /** Add every part of split `node` to the rows, `depth` deep. */
  const walk = (node: LayoutNode, depth: number) => {
    if (!node.split || !node.parts) return
    for (const part of node.parts) {
      rows.push({ part, axis: node.split, depth })
      walk(part, depth + 1)
    }
  }
  if (draft.value) walk(draft.value.layout, 0)
  return rows
})

/** Whether room names `a` and `b` are the same (case and spaces ignored). */
const same = (a: string, b: string) => a.trim().toLowerCase() === b.trim().toLowerCase()

// Room fields that hold other rooms' names (doorways, blocked doorways, open walls).
const ROOM_REFS = ['connects_to', 'no_door_to', 'open_to'] as const

/** Rename a room everywhere it is referenced: layout leaf or rectangle, room list, doorways, entry. */
const renameRoom = (part: { room?: string }, name: string) => {
  const d = draft.value
  const old = part.room
  if (!d || old === undefined) return
  part.room = name
  for (const room of d.rooms) {
    if (same(room.name, old)) room.name = name
    for (const key of ROOM_REFS) {
      if (room[key]) room[key] = room[key]!.map(n => (same(n, old) ? name : n))
    }
  }
  if (d.layout.entry && same(d.layout.entry, old)) d.layout.entry = name
}

const BAY_SIDES = [
  { label: 'None', value: 'none' },
  { label: 'Front', value: 'front' },
  { label: 'Back', value: 'back' },
  { label: 'Left', value: 'left' },
  { label: 'Right', value: 'right' }
]
const BAY_STYLES = [
  { label: 'Angled', value: 'angled' },
  { label: 'Box', value: 'box' }
]

// Wall and ceiling colours a room may be painted (vr_paint.py); unpainted is white.
const PAINT_FIELDS = [
  { key: 'wall_color', label: 'Walls' },
  { key: 'ceiling_color', label: 'Ceiling' }
] as const
const UNPAINTED = '#f4f4f0'
/** Room `room`'s wall or ceiling colour, or white when unpainted. */
const paintValue = (room: PlanRoomSpec, key: 'wall_color' | 'ceiling_color') => room[key] ?? UNPAINTED

/** Add, move or remove a room's accent wall. */
const setAccentSide = (room: PlanRoomSpec, side: string) => {
  if (side === 'none') {
    delete room.accent_wall
    return
  }
  room.accent_wall = { color: '#24344d', ...room.accent_wall, side: side as Side }
}

/** Add, move or remove a room's bay window. */
const setBaySide = (room: PlanRoomSpec, side: string) => {
  if (side === 'none') {
    delete room.bay_window
    return
  }
  room.bay_window = {
    style: 'angled', width: 8, depth: 2.5,
    ...room.bay_window,
    side: side as BayWindowSpec['side']
  }
}

/** Drop a room from the room list and every doorway to it. */
const dropRoom = (d: Draft, name: string) => {
  d.rooms = d.rooms.filter(r => !same(r.name, name))
  for (const room of d.rooms) {
    room.connects_to = (room.connects_to ?? []).filter(n => !same(n, name))
    for (const key of ['no_door_to', 'open_to'] as const) {
      if (room[key]) room[key] = room[key]!.filter(n => !same(n, name))
    }
  }
  if (d.layout.entry && same(d.layout.entry, name)) d.layout.entry = d.rooms[0]?.name
}

/** Turn a room into an outdoor part of the footprint, dropping it from the room list. */
const makeOpen = (part: LayoutNode) => {
  const d = draft.value
  const name = part.room
  if (!d || name === undefined) return
  delete part.room
  part.open = true
  dropRoom(d, name)
}

/** Remove a room from a rectangle plan; the space it covered becomes outside. */
const removeRect = (rect: RectSpec) => {
  const d = draft.value
  if (!d?.layout.rects) return
  d.layout.rects = d.layout.rects.filter(r => r !== rect)
  dropRoom(d, rect.room)
}

// The storeys a room can be on (the backend's MAX_LEVELS); the ground floor has no "level".
const FLOORS = [0, 1, 2, 3].map(n => ({ label: n === 0 ? 'Ground floor' : `Floor ${n + 1}`, value: n }))

/** Put rectangle `rect` on storey `n` (0, the ground floor, has no `level`). */
const setFloor = (rect: RectSpec, n: number) => {
  if (n) rect.level = n
  else delete rect.level
}

/** Add a 10 x 10 ft room on the floor being shown, to the right of that floor's rooms. */
const addRect = () => {
  const d = draft.value
  if (!d?.layout.rects) return
  let n = d.rooms.length + 1
  while (d.rooms.some(r => same(r.name, `Room ${n}`))) n++
  const onFloor = d.layout.rects.filter(r => (r.level ?? 0) === level.value)
  const right = Math.max(0, ...onFloor.map(r => r.x + r.length))
  d.layout.rects.push({ room: `Room ${n}`, x: right, z: 0, length: 10, width: 10, ...(level.value ? { level: level.value } : {}) })
  d.rooms.push({ name: `Room ${n}`, dimensions: { height: 9 }, connects_to: [] })
}

/** Turn an outdoor part back into a (new, unconnected) room. */
const makeRoom = (part: LayoutNode) => {
  const d = draft.value
  if (!d) return
  let n = d.rooms.length + 1
  while (d.rooms.some(r => same(r.name, `Room ${n}`))) n++
  delete part.open
  part.room = `Room ${n}`
  d.rooms.push({ name: part.room, dimensions: { height: 9 }, connects_to: [] })
}

/** Doorways are two-way: adding or removing one updates both rooms. */
const setConnections = (roomName: string, names: string[]) => {
  const d = draft.value
  if (!d) return
  for (const room of d.rooms) {
    if (same(room.name, roomName)) {
      room.connects_to = [...names]
      continue
    }
    const others = (room.connects_to ?? []).filter(n => !same(n, roomName))
    room.connects_to = names.some(n => same(n, room.name)) ? [...others, roomName] : others
  }
}

/** Store a new version and draw the geometry the backend returns for it. */
const applyNewVersion = (data: any) => {
  const renamed = floorPlan.value && data.floor_plan.name !== floorPlan.value.name
  floorPlan.value = data.floor_plan
  showGeometry(data.geometry)
  history.value = []
  showHistory.value = false
  if (renamed) emit('renamed', data.floor_plan.name)
  emit('changed', data.floor_plan)
}

/** PUT `body` as a new floor-plan version. Returns whether it was saved. */
const save = async (body: Record<string, unknown>) => {
  saving.value = true
  saveError.value = null
  try {
    const response = await apiClient.client.put(`/projects/${props.projectId}/floor-plan`, body)
    applyNewVersion(response.data)
    return true
  } catch (err) {
    saveError.value = errorMessage(err, 'Failed to save the floor plan')
    return false
  } finally {
    saving.value = false
  }
}

/** Save the edited draft and close the editor. */
const saveDraft = async () => {
  if (!draft.value) return
  if (await save({ ...clone(draft.value), note: 'Edited in the dashboard' })) cancelEditing()
}

/** Send the typed change to the planner and show the version it makes. */
const refine = async () => {
  const text = instruction.value.trim()
  if (!text || saving.value) return
  saving.value = true
  saveError.value = null
  try {
    const response = await apiClient.client.post(
      `/projects/${props.projectId}/floor-plan/refine`, { instruction: text }
    )
    applyNewVersion(response.data)
    instruction.value = ''
  } catch (err) {
    saveError.value = errorMessage(err, 'Failed to change the floor plan')
  } finally {
    saving.value = false
  }
}

// --- History -------------------------------------------------------------

/** Show or hide the version list, loading it the first time. */
const toggleHistory = async () => {
  showHistory.value = !showHistory.value
  if (!showHistory.value || history.value.length) return
  try {
    const response = await apiClient.client.get(`/projects/${props.projectId}/floor-plans`)
    history.value = response.data?.floor_plans ?? []
  } catch (err) {
    saveError.value = errorMessage(err, 'Failed to load versions')
  }
}

/** Save older version `version` as a new version. */
const restore = (version: FloorPlan) =>
  save({
    name: version.name,
    layout: version.layout,
    rooms: version.rooms,
    note: `Restored version ${version.version}`
  })

watch(() => props.projectId, load, { immediate: true })

/** Apply a change described in `text` through the same refine as the text box (the Design Studio's suggestions). */
const refineWith = (text: string) => {
  instruction.value = text
  return refine()
}
defineExpose({ reload: load, refineWith })
</script>

<style scoped>
.floor-plan {
  width: 100%;
  max-height: 480px;
  display: block;
}
.paint-pick {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 0.85em;
  cursor: pointer;
}
.paint-pick input,
.paint-swatch {
  width: 28px;
  height: 24px;
  padding: 0;
  border: 1px solid rgba(0, 0, 0, 0.25);
  border-radius: 4px;
  background: none;
  cursor: pointer;
}
.room-name,
.room-size {
  /* A halo, so the names read over the furniture */
  paint-order: stroke;
  stroke: rgba(255, 255, 255, 0.75);
  stroke-width: 0.08px;
}
.room-name {
  font-size: 0.42px;
  font-weight: 600;
  fill: #263238;
}
.open-name {
  font-size: 0.45px;
  fill: #7CB342;
  font-style: italic;
}
.room-size {
  font-size: 0.32px;
  fill: #607D8B;
}
.entry {
  font-size: 0.4px;
  font-weight: 600;
  fill: #2E7D32;
}
.furniture {
  fill-opacity: 0.85;
}
.furniture.rug {
  fill-opacity: 0.45;
}
.swatch {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 2px;
  vertical-align: middle;
}
.rendering {
  max-width: 100%;
  max-height: 240px;
  border-radius: 4px;
}
.editor {
  max-height: 640px;
  overflow-y: auto;
}
</style>
