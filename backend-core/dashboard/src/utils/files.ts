import { apiClient } from 'src/services/api'

/** The full URL of a file the backend serves outside /api/v1 (renders, 3D models), given its
 * `path` (`/images/…`); an absolute URL is returned as it is. */
export function fileUrl(path: string): string {
  if (/^https?:/.test(path)) return path
  const base = String(apiClient.client.defaults?.baseURL ?? '').replace(/\/api\/v1\/?$/, '')
  return `${base}${path.startsWith('/') ? '' : '/'}${path}`
}
