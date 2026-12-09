import axios, { AxiosInstance } from 'axios'

/** The backend's REST API (`VITE_API_BASE_URL`, ending in /api/v1). The typed helpers return the
 * response body; `client` is the axios instance for calls that need the whole response. */
export class ApiClient {
  public client: AxiosInstance

  /** @param baseURL The API's base URL. */
  constructor(baseURL: string = import.meta.env.VITE_API_BASE_URL) {
    this.client = axios.create({
      baseURL,
      timeout: 900000, // a floor-plan refine or an image can take minutes
      headers: { 'Content-Type': 'application/json' }
    })
    this.client.interceptors.request.use(config => {
      const token = localStorage.getItem('auth_token')
      if (token) config.headers.Authorization = `Bearer ${token}`
      return config
    })
    this.client.interceptors.response.use(undefined, error => {
      if (error.response?.status === 401 && window.location.pathname !== '/login') {
        localStorage.removeItem('auth_token')
        window.location.href = '/login'
      }
      return Promise.reject(error)
    })
  }

  /** GET `endpoint` with query `params`. Returns the body. */
  async get<T>(endpoint: string, params?: Record<string, unknown>): Promise<T> {
    return (await this.client.get<T>(endpoint, { params })).data
  }

  /** POST `data` to `endpoint`. Returns the body. */
  async post<T>(endpoint: string, data: unknown): Promise<T> {
    return (await this.client.post<T>(endpoint, data)).data
  }

  /** PUT `data` to `endpoint`. Returns the body. */
  async put<T>(endpoint: string, data: unknown): Promise<T> {
    return (await this.client.put<T>(endpoint, data)).data
  }

  /** PATCH `endpoint` with `data`. Returns the body. */
  async patch<T>(endpoint: string, data: unknown): Promise<T> {
    return (await this.client.patch<T>(endpoint, data)).data
  }

  /** DELETE `endpoint`. Returns the body. */
  async delete<T>(endpoint: string): Promise<T> {
    return (await this.client.delete<T>(endpoint)).data
  }
}

export const apiClient = new ApiClient()
