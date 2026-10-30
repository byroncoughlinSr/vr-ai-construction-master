<template>
  <q-page class="auth-page">
    <q-card class="auth-card q-pa-md">
      <q-form @submit.prevent="updatePassword">
        <h2 class="text-h5">Reset Password</h2>
        <p v-if="auth.user" class="text-grey-7">For {{ auth.user.email }}</p>
        <q-input
          class="q-mb-md"
          filled
          clearable
          v-model="password"
          :type="isPwdReset ? 'password' : 'text'"
          name="password"
          label="New password"
          hint="At least 8 characters"
          tabindex="1"
        >
          <template v-slot:append>
            <q-icon
              :tabindex="-1"
              :name="isPwdReset ? 'visibility_off' : 'visibility'"
              class="cursor-pointer"
              @click="isPwdReset = !isPwdReset"
            />
          </template>
        </q-input>
        <q-input
          filled
          clearable
          v-model="confirm_password"
          :type="isPwdConfirmed ? 'password' : 'text'"
          name="confirm_password"
          label="Confirm Password"
          tabindex="2"
        >
          <template v-slot:append>
            <q-icon
              :tabindex="-1"
              :name="isPwdConfirmed ? 'visibility_off' : 'visibility'"
              class="cursor-pointer"
              @click="isPwdConfirmed = !isPwdConfirmed"
            />
          </template>
        </q-input>
        <div class="row justify-center q-pt-lg q-pb-lg">
          <q-btn unelevated label="Reset Password" color="primary" :tabindex="3" type="submit" :disable="!auth.user" />
        </div>
      </q-form>
    </q-card>
  </q-page>
</template>

<script setup lang="ts">
import { onBeforeMount, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import { errorText } from 'src/components/auth/errorText'
import { useAuthStore } from 'src/stores/auth'

const q = useQuasar()
const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const password = ref<string>()
const isPwdConfirmed = ref(true)
const confirm_password = ref<string>()
const isPwdReset = ref(true)

async function updatePassword() {
  if (!password.value) {
    q.notify({ type: 'negative', message: 'Missing Password' })
    return
  }
  if (password.value !== confirm_password.value) {
    q.notify({ type: 'negative', message: 'Passwords do not match' })
    return
  }
  try {
    await auth.updateUser({ password: password.value })
  } catch (e) {
    q.notify({ type: 'negative', message: `Could not reset the password: ${errorText(e)}` })
    return
  }
  q.notify({ type: 'positive', message: 'Password updated' })
  await router.push('/')
}

async function verifyToken(token: string) {
  try {
    await auth.renewToken(token)
  } catch {
    q.notify({ type: 'negative', message: 'The link has expired. Ask for a new one' })
    await router.push({ name: 'confirm_password' })
  }
}

onBeforeMount(async () => {
  const token = Array.isArray(route.query.token) ? route.query.token[0] : route.query.token
  if (token) {
    await verifyToken(token)
  } else if (!(await auth.ensureLoginUser())) {
    q.notify({ type: 'negative', message: 'Ask to reset password' })
    await router.push({ name: 'confirm_password' })
  }
})
</script>
