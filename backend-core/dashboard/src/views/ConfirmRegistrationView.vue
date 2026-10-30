<template>
  <q-page class="auth-page">
    <q-card class="auth-card q-pa-md">
      <div v-if="token" class="text-body1">{{ verifying ? 'Verifying your email…' : 'Email verified' }}</div>

      <p v-else class="text-grey-7">
        A confirmation email has been sent to your registered email account.
        Please click on the link in the email to confirm registration. You may
        also need to check your spam folder. You can request a new
        confirmation below.
      </p>

      <div class="q-mt-md row justify-center">
        <q-input
          filled
          clearable
          v-model="email"
          type="email"
          name="email"
          label="Email"
          tabindex="1"
          v-on:keyup.enter="resend"
          class="full-width"
        />
      </div>
      <div class="row justify-center q-pt-lg q-pb-md">
        <q-btn unelevated label="Resend email Verification" color="primary" @click="resend" />
      </div>
      <div class="text-center">
        <router-link to="/signin" class="auth-link">Back to sign in</router-link>
      </div>
    </q-card>
  </q-page>
</template>

<script setup lang="ts">
import { onBeforeMount, ref } from 'vue'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import { errorStatus } from 'src/components/auth/errorText'
import { useAuthStore } from 'src/stores/auth'

const $q = useQuasar()
const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const email = ref<string | null>(typeof route.query.email === 'string' ? route.query.email : null)
const token = ref<string | null>(null)
const verifying = ref(false)

async function resend() {
  if (!email.value) {
    $q.notify({ type: 'negative', message: 'Missing Email' })
    return
  }
  try {
    await auth.sendConfirmEmail(email.value)
    $q.notify({ type: 'positive', message: 'Please check your email for the confirmation link' })
  } catch (error) {
    $q.notify({
      type: 'negative',
      message: errorStatus(error) === 429 ? 'An email was just sent. Wait a minute before asking again' : 'Could not send the email'
    })
  }
}

async function getNewToken(prevToken: string) {
  verifying.value = true
  try {
    await auth.renewToken(prevToken)
    $q.notify({ type: 'positive', message: 'Email Verified. You are now signed in' })
    await router.push('/')
  } catch (err) {
    console.log('Error renewing token: ', err)
    token.value = null
    $q.notify({ type: 'negative', message: 'The link has expired. Please resend email verification.' })
  } finally {
    verifying.value = false
  }
}

onBeforeMount(async () => {
  const tokenArg = Array.isArray(route.query.token) ? route.query.token[0] : route.query.token
  if (tokenArg) {
    token.value = tokenArg
    await getNewToken(tokenArg)
  }
})
</script>
