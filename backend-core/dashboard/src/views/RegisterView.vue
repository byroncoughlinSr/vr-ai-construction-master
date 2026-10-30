<template>
  <q-page class="auth-page">
    <q-card class="auth-card">
      <!-- Header -->
      <q-card-section class="auth-card__header">
        <div class="text-h5 flex items-center justify-center q-my-sm">
          <q-icon name="person_add" size="md" class="q-mr-sm" />
          Create Your Account
        </div>
      </q-card-section>

      <q-separator />

      <!-- Registration Form -->
      <q-card-section class="q-pa-md">
        <registration-form :loading="loading" @do-register="doRegister" />
      </q-card-section>
    </q-card>
  </q-page>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { Notify } from 'quasar'
import { useRouter } from 'vue-router'
import RegistrationForm, { type FormData } from 'src/components/auth/RegistrationForm.vue'
import { errorStatus, errorText } from 'src/components/auth/errorText'
import { useAuthStore } from 'src/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const loading = ref(false)

function validate(formData: FormData): string | null {
  if (!formData.email) return 'Missing Email'
  if (!formData.handle) return 'Missing Handle'
  if (!formData.name) return 'Missing Name field'
  if (!formData.password) return 'Missing Password'
  return null
}

async function doRegister(formData: FormData) {
  const problem = validate(formData)
  if (problem) {
    Notify.create({ type: 'negative', message: problem })
    return
  }
  loading.value = true
  try {
    const res = await auth.registerUser({
      name: formData.name!, email: formData.email!, handle: formData.handle!, password: formData.password!
    })
    if (res.user.confirmed) {
      // The first account: the admin, confirmed at once.
      await auth.signin(formData.email!, formData.password!)
      Notify.create({ type: 'positive', message: '✅ Account created. You are the administrator and are signed in.' })
      await router.push('/')
    } else {
      Notify.create({
        type: 'positive',
        message: '✅ Account created successfully. Please check your email for a confirmation link.'
      })
      await router.push({ name: 'confirm_registration', query: { email: res.user.email } })
    }
  } catch (error) {
    const status = errorStatus(error)
    Notify.create({
      type: 'negative',
      message: status === 409 || status === 422 ? `❌ ${errorText(error)}` : '❌ There was an error creating your account.'
    })
  } finally {
    loading.value = false
  }
}
</script>
