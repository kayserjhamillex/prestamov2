import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { useAuth } from '@/stores/auth'

export const api = axios.create({ baseURL: '/api/v1' })

api.interceptors.request.use((config) => {
  const token = useAuth.getState().accessToken
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Un único refresh en curso aunque fallen varias peticiones a la vez.
let refreshing: Promise<string | null> | null = null

async function refreshAccess(): Promise<string | null> {
  const { refreshToken, setTokens, logout } = useAuth.getState()
  if (!refreshToken) return null
  try {
    const { data } = await axios.post('/api/v1/auth/refresh', { refresh_token: refreshToken })
    setTokens(data.access_token, data.refresh_token)
    return data.access_token as string
  } catch {
    logout()
    return null
  }
}

api.interceptors.response.use(
  (r) => r,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined
    if (error.response?.status === 401 && original && !original._retry) {
      original._retry = true
      refreshing ??= refreshAccess().finally(() => (refreshing = null))
      const token = await refreshing
      if (token) {
        original.headers.Authorization = `Bearer ${token}`
        return api(original)
      }
    }
    return Promise.reject(error)
  },
)

/** Mensaje legible de un error de la API (FastAPI devuelve `detail` string o lista). */
export function errorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail) && detail.length) {
      const d = detail[0] as { loc?: string[]; msg?: string }
      const field = d.loc?.slice(-1)[0]
      return field ? `${field}: ${d.msg}` : (d.msg ?? 'Datos inválidos')
    }
    if (!err.response) return 'Sin conexión con el servidor'
  }
  return 'Ocurrió un error inesperado'
}
