import { defineStore } from 'pinia'
import { apiClient } from 'src/services/api'
import type { User, AuthTokens } from 'src/types/models'

const TOKEN_KEY = 'auth_token'
const devMode = import.meta.env.VITE_DEV_MODE === 'true'

/** The signed-in user. With VITE_DEV_MODE=true (the default setup) nobody signs in and every page
 * is open; otherwise the login page posts to /auth/login and keeps the token for the API client. */
export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as User | null,
    token: localStorage.getItem(TOKEN_KEY)
  }),

  getters: {
    /** Whether pages may be shown: always in dev mode, else once signed in. */
    isAuthenticated: (state): boolean => devMode || (!!state.token && !!state.user),
    /** The user's name, for the header and as the author of logged activity. */
    fullName: (state): string =>
      state.user ? `${state.user.first_name} ${state.user.last_name}`.trim() : devMode ? 'Developer User' : ''
  },

  actions: {
    /** Sign in with `credentials`, keeping the token. Throws when the backend refuses. */
    async login(credentials: { username: string; password: string }): Promise<void> {
      const response = await apiClient.post<{ user: User; tokens: AuthTokens }>('/auth/login', credentials)
      this.user = response.user
      this.token = response.tokens.access_token
      localStorage.setItem(TOKEN_KEY, this.token)
    },

    /** Sign out (the backend is told when it can be) and forget the token. */
    async logout(): Promise<void> {
      try {
        if (this.token) await apiClient.post('/auth/logout', {})
      } catch {
        /* signed out locally either way */
      } finally {
        this.user = null
        this.token = null
        localStorage.removeItem(TOKEN_KEY)
      }
    }
  }
})
