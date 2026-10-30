import { defineStore } from 'pinia'
import { apiClient } from 'src/services/api'
import type { User } from 'src/types/models'

// The dashboard login (backend app/services/auth_service.py), after SenseCraft's:
// register → confirmation email → its link signs you in; "forgot password" emails a
// link that signs you in on the page that sets a new one. The token is kept in
// localStorage under auth_token, which services/api.ts sends with every request.
const TOKEN_KEY = 'auth_token'

export const DEV_MODE = import.meta.env.VITE_DEV_MODE === 'true'

interface AuthState {
  user: User | null
  token: string | null
}

interface SignedIn {
  token: string
  user: User
}

export interface RegisterData {
  name: string
  email: string
  handle: string
  password: string
}

function storedToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    user: null,
    token: storedToken()
  }),

  getters: {
    // The Vite dev server (.env VITE_DEV_MODE=true) skips the login.
    isAuthenticated: (state): boolean => DEV_MODE || (!!state.token && !!state.user),
    isAdmin: (state): boolean => !!state.user?.permissions?.includes('admin'),
    fullName: (state): string => state.user?.name || (DEV_MODE ? 'Developer User' : '')
  },

  actions: {
    setSignedIn({ token, user }: SignedIn): void {
      this.token = token
      this.user = user
      try {
        localStorage.setItem(TOKEN_KEY, token)
      } catch {
        // private window: signed in until the page closes
      }
    },

    clear(): void {
      this.token = null
      this.user = null
      try {
        localStorage.removeItem(TOKEN_KEY)
      } catch {
        // nothing stored
      }
    },

    // 403 "invalid confirmed / ..." until the confirmation link has been opened.
    async signin(email: string, password: string): Promise<User> {
      const res = await apiClient.post<SignedIn>('/auth/signin', { email: email.trim().toLowerCase(), password })
      this.setSignedIn(res)
      return res.user
    },

    async registerUser(data: RegisterData): Promise<{ user: User; email_sent: boolean }> {
      return apiClient.post('/auth/register', { ...data, email: data.email.trim().toLowerCase() })
    },

    // A confirmation email (not yet confirmed) or a password reset link (confirmed).
    async sendConfirmEmail(email: string): Promise<void> {
      await apiClient.post('/auth/send-login-email', { email: email.trim().toLowerCase() })
    },

    // Swaps a token (an email link's, or the stored one) for a fresh sign-in.
    async renewToken(token: string): Promise<User> {
      const res = await apiClient.post<SignedIn>('/auth/renew', { token })
      this.setSignedIn(res)
      return res.user
    },

    // The signed-in user, renewing a stored token once per page load; false when
    // there is none or it has expired.
    async ensureLoginUser(): Promise<boolean> {
      if (this.user) return true
      if (!this.token) return false
      try {
        await this.renewToken(this.token)
        return true
      } catch {
        this.clear()
        return false
      }
    },

    async updateUser(data: { name?: string; password?: string }): Promise<User> {
      this.user = await apiClient.patch<User>('/auth/me', data)
      return this.user
    },

    logout(): void {
      this.clear()
    }
  }
})
