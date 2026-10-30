<template>
  <q-page class="auth-page">
    <signin-card :loading="loading" @do-login="doLogin" />
  </q-page>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useQuasar } from 'quasar'
import SigninCard from 'src/components/auth/SigninCard.vue'
import { errorStatus, errorText } from 'src/components/auth/errorText'
import { useAuthStore } from 'src/stores/auth'

const router = useRouter()
const route = useRoute()
const $q = useQuasar()
const auth = useAuthStore()
const loading = ref(false)

async function doLogin(email: string, password: string) {
  if (!email || !password) {
    $q.notify({ type: 'negative', message: 'Enter your email and password' })
    return
  }
  loading.value = true
  try {
    await auth.signin(email, password)
    $q.notify({ type: 'positive', message: 'You are logged in' })
    const next = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.push(next.startsWith('/') ? next : '/')
  } catch (error) {
    console.log('error message ', errorText(error))
    if (errorStatus(error) === 403) {
      $q.notify({ type: 'negative', message: 'You have not been confirmed. Check your email for confirmation link' })
    } else if (errorStatus(error) === 429) {
      $q.notify({ type: 'negative', message: 'Too many tries. Wait a minute and try again' })
    } else {
      $q.notify({ type: 'negative', message: 'Problem signing in: verify you have entered the correct email and password' })
    }
  } finally {
    loading.value = false
  }
}
</script>
