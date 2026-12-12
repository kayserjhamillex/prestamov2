import { useQuery } from '@tanstack/react-query'
import { api } from './client'
import type { Page, Usuario, Zona } from './types'

export function useZonas() {
  return useQuery({
    queryKey: ['config', 'zonas'],
    queryFn: async () => (await api.get<Zona[]>('/config/zonas')).data,
    staleTime: 5 * 60_000,
  })
}

export function useCobradores(enabled = true) {
  return useQuery({
    queryKey: ['usuarios', 'cobradores'],
    queryFn: async () =>
      (await api.get<Page<Usuario>>('/usuarios', { params: { rol: 'COBRADOR', activo: true, size: 200 } })).data.items,
    staleTime: 5 * 60_000,
    enabled,
  })
}

/** Descarga un recurso protegido (requiere Authorization) como object URL. */
export async function fetchBlobUrl(path: string): Promise<string> {
  const { data } = await api.get(path, { responseType: 'blob' })
  return URL.createObjectURL(data as Blob)
}

/** Descarga (o abre) un PDF protegido. */
export async function downloadPdf(path: string, filename: string, open = false) {
  const url = await fetchBlobUrl(path)
  if (open) {
    window.open(url, '_blank')
  } else {
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
