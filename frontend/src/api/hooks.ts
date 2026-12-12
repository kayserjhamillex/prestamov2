import { useQuery } from '@tanstack/react-query'
import axios from 'axios'
import { toast } from 'sonner'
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

/** Ruta HTML equivalente a una ruta de PDF (`x.pdf` → `x.html`, `formato=pdf` → `formato=html`). */
function rutaHtml(path: string): string | null {
  const html = path.replace(/\.pdf(?=\?|$)/, '.html').replace(/([?&]formato=)pdf\b/, '$1html')
  return html === path ? null : html
}

/**
 * Obtiene un documento protegido. Si el servidor no puede generar PDF (503: faltan las
 * librerías de WeasyPrint, típico en desarrollo en Windows), trae la versión HTML del mismo
 * documento y la abre con el diálogo de impresión, desde donde se puede guardar como PDF.
 */
async function fetchDocumento(path: string): Promise<{ url: string; esHtml: boolean }> {
  try {
    const { data } = await api.get(path, { responseType: 'blob' })
    return { url: URL.createObjectURL(data as Blob), esHtml: false }
  } catch (e) {
    const html = rutaHtml(path)
    if (!html || !axios.isAxiosError(e) || e.response?.status !== 503) throw e
    const { data } = await api.get<string>(html, { responseType: 'text' })
    const conPrint = data.replace(/<\/body>/i, '<script>window.onload=()=>setTimeout(()=>window.print(),300)</script></body>')
    toast.info('PDF no disponible en este servidor: se abrió la versión para imprimir o guardar como PDF.')
    return { url: URL.createObjectURL(new Blob([conPrint], { type: 'text/html' })), esHtml: true }
  }
}

/** Descarga un recurso protegido (requiere Authorization) como object URL. */
export async function fetchBlobUrl(path: string): Promise<string> {
  return (await fetchDocumento(path)).url
}

/** Descarga (o abre) un PDF protegido. */
export async function downloadPdf(path: string, filename: string, open = false) {
  const { url, esHtml } = await fetchDocumento(path)
  // La versión HTML de respaldo siempre se abre: descargarla como .pdf daría un archivo inválido.
  if (open || esHtml) {
    window.open(url, '_blank')
  } else {
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
