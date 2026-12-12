/**
 * Cobranza sin señal: guarda la ruta del día y una cola de operaciones (pagos y visitas) en IndexedDB.
 * Cada operación lleva su idempotency_key: si un envío se repite (respuesta perdida, doble sync),
 * el servidor devuelve el mismo registro y nunca duplica el cobro.
 */
import { isAxiosError } from 'axios'
import { useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { RutaItem } from '@/api/types'
import { useAuth } from '@/stores/auth'

const DB_NAME = 'credidiario'
const DB_VERSION = 1

export type OpTipo = 'pago' | 'visita'
export interface OpCola {
  key: string // idempotency_key
  tipo: OpTipo
  body: Record<string, unknown>
  creado: string // ISO
  resumen: string // texto para mostrar al cobrador
  credito_id: number
  usuario_id: number // solo se envía con la sesión de quien la registró
  monto?: string
  intentos: number
  error?: string // rechazo definitivo del servidor (4xx): requiere revisión
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains('kv')) db.createObjectStore('kv')
      if (!db.objectStoreNames.contains('cola')) db.createObjectStore('cola', { keyPath: 'key' })
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function tx<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const t = db.transaction(store, mode)
    const req = fn(t.objectStore(store))
    t.oncomplete = () => resolve(req.result)
    t.onerror = () => reject(t.error)
    t.onabort = () => reject(t.error)
  })
}

// ------------------------------------------------------------------ estado observable (para React)
type Estado = { online: boolean; pendientes: OpCola[]; sincronizando: boolean; ultimaSync: string | null }
let estado: Estado = {
  online: typeof navigator === 'undefined' ? true : navigator.onLine,
  pendientes: [],
  sincronizando: false,
  ultimaSync: null,
}
const listeners = new Set<() => void>()
function set(p: Partial<Estado>) {
  estado = { ...estado, ...p }
  listeners.forEach((l) => l())
}
export function useOffline(): Estado {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => estado,
  )
}

async function refrescarCola() {
  const ops = await tx<OpCola[]>('cola', 'readonly', (s) => s.getAll() as IDBRequest<OpCola[]>)
  ops.sort((a, b) => a.creado.localeCompare(b.creado))
  set({ pendientes: ops })
  return ops
}

// ------------------------------------------------------------------ ruta en caché
const rutaKey = (userId: number) => `ruta:${userId}`

export async function guardarRuta(userId: number, items: RutaItem[]) {
  await tx('kv', 'readwrite', (s) => s.put({ fecha: hoyLima(), guardado: new Date().toISOString(), items }, rutaKey(userId)))
}

export async function leerRuta(userId: number): Promise<{ fecha: string; guardado: string; items: RutaItem[] } | undefined> {
  return tx('kv', 'readonly', (s) => s.get(rutaKey(userId)))
}

export const hoyLima = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Lima' })

export const nuevaKey = () => crypto.randomUUID().replace(/-/g, '')

// ------------------------------------------------------------------ cola
export async function encolar(op: Omit<OpCola, 'intentos' | 'creado'>) {
  await tx('cola', 'readwrite', (s) => s.put({ ...op, intentos: 0, creado: new Date().toISOString() }))
  await refrescarCola()
}

export async function descartar(key: string) {
  await tx('cola', 'readwrite', (s) => s.delete(key))
  await refrescarCola()
}

const URL_OP: Record<OpTipo, string> = { pago: '/pagos', visita: '/ruta/visitas' }

/** Envía la cola en orden. Errores de red: se reintenta luego. Rechazos 4xx: quedan marcados para revisión. */
export async function sincronizar(): Promise<{ enviados: number; rechazados: number }> {
  if (estado.sincronizando || !navigator.onLine || !useAuth.getState().user) return { enviados: 0, rechazados: 0 }
  set({ sincronizando: true })
  let enviados = 0
  let rechazados = 0
  try {
    const ops = await refrescarCola()
    const yo = useAuth.getState().user?.id
    for (const op of ops) {
      if (op.error || op.usuario_id !== yo) continue
      try {
        await api.post(URL_OP[op.tipo], op.body)
        await tx('cola', 'readwrite', (s) => s.delete(op.key))
        enviados++
      } catch (e) {
        const st = isAxiosError(e) ? e.response?.status : undefined
        if (st && st >= 400 && st < 500 && st !== 401 && st !== 408 && st !== 429) {
          const detail = isAxiosError(e) ? e.response?.data?.detail : undefined
          const msg = typeof detail === 'string' ? detail : 'Rechazado por el servidor'
          await tx('cola', 'readwrite', (s) => s.put({ ...op, intentos: op.intentos + 1, error: msg }))
          rechazados++
        } else {
          await tx('cola', 'readwrite', (s) => s.put({ ...op, intentos: op.intentos + 1 }))
          break // sin red o servidor caído: se intenta en la próxima ocasión
        }
      }
    }
  } finally {
    await refrescarCola()
    set({ sincronizando: false, ultimaSync: new Date().toISOString() })
  }
  return { enviados, rechazados }
}

let iniciado = false
/** Escucha la conexión y sincroniza al volver la señal y cada 60 s. */
export function iniciarOffline(onSync?: (r: { enviados: number; rechazados: number }) => void) {
  if (iniciado) return
  iniciado = true
  const run = () => sincronizar().then((r) => (r.enviados || r.rechazados) && onSync?.(r))
  window.addEventListener('online', () => {
    set({ online: true })
    run()
  })
  window.addEventListener('offline', () => set({ online: false }))
  setInterval(run, 60_000)
  refrescarCola().then(run)
}

/** ¿El error es de conectividad (sin respuesta del servidor)? */
export const esErrorDeRed = (e: unknown) => isAxiosError(e) && !e.response
