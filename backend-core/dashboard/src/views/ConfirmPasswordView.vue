<template>
  <q-page class="auth-page">
    <q-card class="auth-card q-pa-md">
      <q-form @submit.prevent="sendConfirmationEmail">
        <h2 class="text-h5">Reset Your Password</h2>
        <p class="text-grey-7">
          Please enter your email address. You will receive a link to create a
          new password via email
        </p>
        <q-input
          class="q-mb-md"
          filled
          clearable
          v-model="email"
          type="email"
          name="email"
          label="Email"
          tabindex="1"
        >
          <template v-slot:prepend>
            <q-icon name="email" :tabindex="-1" />
          </template>
        </q-input>
        <div class="row justify-center q-pt-lg q-pb-md">
          <q-btn unelevated label="Send password reset email" color="primary" type="submit" />
        </div>
        <div class="text-center">
          <router-link to="/signin" class="auth-link">Back to sign in</router-link>
        </div>
      </q-form>
    </q-card>
  </q-page>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useQuasar } from 'quasar'
import { errorStatus } from 'src/components/auth/errorText'
import { useAuthStore } from 'src/stores/auth'

const q = useQuasar()
const auth = useAuthStore()
const email = ref<string | undefined>(undefined)

async function sendConfirmationEmail() {
  if (!email.value) {
    q.notify({ type: 'negative', message: 'Missing Email' })
    return
  }
  try {
    await auth.sendConfirmEmail(email.value)
    q.notify({ type: 'positive', message: 'Please check email for confirmation link' })
  } catch (err) {
    q.notify({
      type: 'negative',
      message: errorStatus(err) === 429 ? 'An email was just sent. Wait a minute before asking again' : 'Could not reset the password'
    })
    console.log(err)
  }
}
</script>
