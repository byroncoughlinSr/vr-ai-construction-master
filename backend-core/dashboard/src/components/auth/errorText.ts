import axios from 'axios'

// The backend's message for a failed auth call (FastAPI puts it in `detail`).
export function errorText(error: unknown): string {
  if (axios.isAxiosError(error) && error.response) {
    const detail = error.response.data?.detail
    return typeof detail === 'string' ? detail : String(error.response.status)
  }
  return String(error)
}

export function errorStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined
}
