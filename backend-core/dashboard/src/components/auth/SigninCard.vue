<template>
  <q-card class="auth-card">
    <q-card-section class="auth-card__header">
      <q-icon name="architecture" size="40px" class="q-mt-sm" />
      <h3 class="text-h5 q-my-sm">Welcome back!</h3>
      <div class="text-caption">VR Construction</div>
    </q-card-section>
    <q-card-section>
      <q-form class="q-px-sm">
        <div class="q-mb-sm">
          <q-input
            clearable
            filled
            square
            v-model="mail"
            :tabindex="1"
            name="email"
            type="email"
            label="Email"
          >
            <template v-slot:prepend>
              <q-icon name="email" />
            </template>
          </q-input>
        </div>
        <q-input
          square
          v-model="pass"
          tabindex="2"
          filled
          :type="isPwdSignIn ? 'password' : 'text'"
          v-on:keyup.enter="doLogin"
          name="pass"
          label="Password"
        >
          <template v-slot:append>
            <q-icon
              :tabindex="-1"
              :name="isPwdSignIn ? 'visibility_off' : 'visibility'"
              class="cursor-pointer"
              @click="isPwdSignIn = !isPwdSignIn"
            />
          </template>

          <template v-slot:prepend>
            <q-icon name="lock" />
          </template>
        </q-input>
      </q-form>
    </q-card-section>
    <div class="text-center q-gutter-md">
      <q-card-section>
        <q-card-actions>
          <q-btn
            name="loginBtn"
            data-test="login-btn"
            size="lg"
            unelevated
            color="primary"
            label="Log in"
            class="full-width"
            :loading="loading"
            @click="doLogin"
          />
        </q-card-actions>
        <q-card-section class="text-center q-pa-sm">
          <router-link to="/register" class="auth-link">New user?</router-link>
          <div>
            <router-link to="/confirmPassword" class="auth-link">Forgot password?</router-link>
          </div>
        </q-card-section>
      </q-card-section>
    </div>
  </q-card>
</template>

<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ loading?: boolean }>()
const emit = defineEmits<{ (e: 'doLogin', email: string, password: string): void }>()

const isPwdSignIn = ref(true)
const mail = ref('')
const pass = ref('')

const doLogin = () => emit('doLogin', mail.value || '', pass.value || '')
</script>
