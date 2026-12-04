<template>
  <div class="vignette" :style="{ background: wall }" role="img" :aria-label="`Preview of a ${roomType} in this style`">
    <div v-if="accentStrip" class="accent" :class="`accent--${accentStrip}`" :style="{ background: s.accent_wall_color! }" />
    <div class="floor" />
    <div v-if="roomType !== 'bathroom'" class="rug" :style="{ background: s.rug || '#cdbfa8' }" />

    <template v-if="roomType === 'living' || roomType === 'family'">
      <div class="sofa" :style="{ '--c': s.upholstery || '#7d8a96', '--w': wood }">
        <span class="back" /><span class="seat" /><span class="arm l" /><span class="arm r" />
      </div>
      <div class="armchair" :style="{ '--c': s.accent || '#a39282' }"><span class="back" /><span class="seat" /></div>
      <div class="coffee" :style="{ background: wood }" />
    </template>

    <template v-else-if="roomType === 'bedroom'">
      <div class="headboard" :style="{ background: wood }" />
      <div class="bed" :style="{ background: s.bedding || '#9fb3c8' }"><span class="pillow" /><span class="pillow" /></div>
      <div class="nightstand" :style="{ background: wood }" />
    </template>

    <template v-else-if="roomType === 'dining'">
      <div class="chair l" :style="{ background: wood }" />
      <div class="chair r" :style="{ background: wood }" />
      <div class="table" :style="{ '--w': wood }"><span class="top" /><span class="leg l" /><span class="leg r" /></div>
    </template>

    <template v-else-if="roomType === 'office'">
      <div class="shelf" :style="{ background: wood }"><span v-for="k in 3" :key="k" /></div>
      <div class="desk" :style="{ '--w': wood }"><span class="top" /><span class="leg l" /><span class="leg r" /></div>
      <div class="desk-chair" :style="{ background: s.upholstery || '#262626' }" />
    </template>

    <template v-else>
      <div class="mirror" />
      <div class="vanity" :style="{ background: s.vanity || '#f0ede6' }"><span class="basin" /></div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

export type RoomType = 'living' | 'family' | 'dining' | 'bedroom' | 'office' | 'bathroom'
// The look fields of a room style (room_style_service.clean_style); a null colour keeps the piece's own.
export interface RoomStyleFields {
  upholstery: string | null
  accent: string | null
  wood: string | null
  rug: string | null
  bedding: string | null
  vanity: string | null
  wall_color: string | null
  accent_wall_color: string | null
  accent_wall_side: string | null
  ceiling_color: string | null
  models: Record<string, number>
  items?: { type: string; model_id: number | null; count: number }[]
}

const props = defineProps<{ styleFields: RoomStyleFields; roomType: RoomType }>()
const s = computed(() => props.styleFields)
const wood = computed(() => s.value.wood || '#8b6a4f')
// The back wall is the one we look at: an accent there colours it all; a side one shows as a strip.
const wall = computed(() =>
  s.value.accent_wall_color && s.value.accent_wall_side === 'back' ? s.value.accent_wall_color : s.value.wall_color || '#efede8'
)
const accentStrip = computed(() =>
  s.value.accent_wall_color && ['left', 'right'].includes(s.value.accent_wall_side ?? '') ? s.value.accent_wall_side : null
)
</script>

<style scoped>
.vignette { position: relative; height: 120px; overflow: hidden; }
.accent { position: absolute; top: 0; bottom: 28px; width: 16%; }
.accent--left { left: 0; clip-path: polygon(0 0, 100% 12%, 100% 100%, 0 100%); }
.accent--right { right: 0; clip-path: polygon(0 12%, 100% 0, 100% 100%, 0 100%); }
.floor { position: absolute; left: 0; right: 0; bottom: 0; height: 28px; background: #c8b496; box-shadow: inset 0 1px 0 rgba(0, 0, 0, 0.12); }
.rug { position: absolute; left: 18%; right: 18%; bottom: 6px; height: 16px; border-radius: 50%; opacity: 0.95; }
span { display: block; position: absolute; }

/* Living and family rooms */
.sofa { position: absolute; left: 22%; width: 42%; bottom: 20px; height: 40px; }
.sofa .back { left: 6%; right: 6%; top: 0; height: 60%; background: var(--c); border-radius: 6px 6px 2px 2px; filter: brightness(0.92); }
.sofa .seat { left: 6%; right: 6%; bottom: 4px; height: 45%; background: var(--c); border-radius: 3px; }
.sofa .arm { bottom: 4px; width: 9%; height: 70%; background: var(--c); border-radius: 5px 5px 2px 2px; filter: brightness(0.85); }
.sofa .arm.l { left: 0; } .sofa .arm.r { right: 0; }
.sofa::after { content: ''; position: absolute; left: 4%; right: 4%; bottom: 0; height: 4px; border-left: 3px solid var(--w); border-right: 3px solid var(--w); }
.armchair { position: absolute; right: 12%; width: 15%; bottom: 18px; height: 34px; }
.armchair .back { left: 0; right: 0; top: 0; height: 65%; background: var(--c); border-radius: 8px 8px 2px 2px; filter: brightness(0.9); }
.armchair .seat { left: 0; right: 0; bottom: 0; height: 45%; background: var(--c); border-radius: 3px; }
.coffee { position: absolute; left: 32%; width: 22%; bottom: 10px; height: 8px; border-radius: 2px; }

/* Bedroom */
.headboard { position: absolute; left: 26%; width: 40%; bottom: 30px; height: 46px; border-radius: 6px 6px 0 0; }
.bed { position: absolute; left: 22%; width: 48%; bottom: 12px; height: 30px; border-radius: 4px; box-shadow: inset 0 -6px 0 rgba(0, 0, 0, 0.08); }
.bed .pillow { top: -7px; width: 30%; height: 10px; background: #fbfaf7; border-radius: 5px; }
.bed .pillow:first-child { left: 12%; } .bed .pillow:last-child { right: 12%; }
.nightstand { position: absolute; left: 73%; width: 9%; bottom: 20px; height: 22px; border-radius: 2px; }

/* Dining room */
.table { position: absolute; left: 24%; width: 52%; bottom: 14px; height: 36px; }
.table .top { left: 0; right: 0; top: 0; height: 7px; background: var(--w); border-radius: 2px; }
.table .leg { top: 6px; bottom: 0; width: 5px; background: var(--w); filter: brightness(0.85); }
.table .leg.l { left: 8%; } .table .leg.r { right: 8%; }
.chair { position: absolute; bottom: 14px; width: 9%; height: 46px; border-radius: 3px 3px 0 0; filter: brightness(0.9); }
.chair.l { left: 17%; } .chair.r { right: 17%; }

/* Office */
.shelf { position: absolute; left: 8%; width: 18%; bottom: 20px; height: 82px; border-radius: 2px; }
.shelf span { left: 10%; right: 10%; height: 3px; background: rgba(0, 0, 0, 0.25); }
.shelf span:nth-child(1) { top: 25%; } .shelf span:nth-child(2) { top: 50%; } .shelf span:nth-child(3) { top: 75%; }
.desk { position: absolute; left: 38%; width: 42%; bottom: 14px; height: 36px; }
.desk .top { left: 0; right: 0; top: 0; height: 6px; background: var(--w); border-radius: 2px; }
.desk .leg { top: 5px; bottom: 0; width: 5px; background: var(--w); filter: brightness(0.85); }
.desk .leg.l { left: 4%; } .desk .leg.r { right: 4%; }
.desk-chair { position: absolute; left: 52%; width: 12%; bottom: 10px; height: 34px; border-radius: 8px 8px 3px 3px; }

/* Bathroom */
.mirror { position: absolute; left: 36%; width: 28%; top: 12px; height: 40px; background: #c9d3d8; border: 3px solid #3a3a3a; border-radius: 3px; }
.vanity { position: absolute; left: 28%; width: 44%; bottom: 14px; height: 34px; border-radius: 2px; box-shadow: inset 0 4px 0 #e8e4dc, inset 0 -2px 0 rgba(0, 0, 0, 0.1); }
.vanity .basin { left: 40%; width: 20%; top: -3px; height: 6px; background: #ffffff; border-radius: 50%; }
</style>
