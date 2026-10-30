<template>
  <q-layout view="hHh lpR fFf">
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<style lang="sass">
// The sign-in, registration and password pages (after SenseCraft's).
.auth-page
  position: relative
  min-height: 100vh
  display: flex
  align-items: center
  justify-content: center
  padding: 24px 16px
  box-sizing: border-box
  background: radial-gradient(circle at 20% 15%, var(--app-accent-soft), transparent 55%), var(--app-bg)

.auth-card
  width: 420px
  max-width: 100%
  border-radius: 14px
  box-shadow: 0 12px 40px rgba(15, 23, 42, 0.12)

.auth-card__header
  background: var(--q-primary)
  color: #ffffff
  text-align: center
  border-radius: 14px 14px 0 0

.auth-card__header h3
  color: #ffffff

.auth-link
  color: var(--app-muted)
</style>
