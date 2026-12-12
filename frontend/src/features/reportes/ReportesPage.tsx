import { keepPreviousData, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { FileSpreadsheet, FileText } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { fetchBlobUrl, useCobradores, useZonas } from '@/api/hooks'
import { Button, Empty, Field, PageHeader, Spinner } from '@/components/ui'
import { fecha, money, pct } from '@/lib/format'
import { useAuth } from '@/stores/auth'

type Tipo = 'texto' | 'money' | 'int' | 'pct' | 'fecha'
interface Col {
  key: string
  label: string
  tipo: Tipo
  total: boolean
}
interface Tabla {
  titulo: string
  columnas: Col[]
  filas: Record<string, string | number | null>[]
  totales: Record<string, string | number | null> | null
}
export interface Reporte {
  clave: string
  titulo: string
  subtitulo: string
  kpis: { label: string; valor: string | number; tipo: Tipo; tono: 'red' | 'green' | null }[]
  tablas: Tabla[]
  nota: string | null
}
interface Meta {
  clave: string
  titulo: string
  descripcion: string
  fechas: boolean
  estado: boolean
  dias?: boolean
  limite?: boolean
}

const hoy = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Lima' })
const inicioMes = () => hoy().slice(0, 8) + '01'

export function formatear(v: string | number | null | undefined, tipo: Tipo): string {
  if (v === null || v === undefined || v === '') return ''
  if (tipo !== 'texto' && tipo !== 'fecha' && Number.isNaN(Number(v))) return String(v) // p. ej. "TOTAL"
  switch (tipo) {
    case 'money':
      return money(v)
    case 'pct':
      return pct(v)
    case 'int':
      return Number(v).toLocaleString('es-PE')
    case 'fecha':
      return fecha(String(v))
    default:
      return String(v)
  }
}

const NUM: Tipo[] = ['money', 'int', 'pct']

export async function descargar(path: string, nombre: string, abrir: boolean) {
  try {
    const url = await fetchBlobUrl(path)
    if (abrir) window.open(url, '_blank')
    else {
      const a = document.createElement('a')
      a.href = url
      a.download = nombre
      a.click()
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000)
  } catch (e) {
    toast.error(errorMessage(e))
  }
}

export function ReporteView({ r }: { r: Reporte }) {
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {r.kpis.map((k) => (
          <div key={k.label} className="rounded-md border border-stone-200 bg-white px-4 py-3">
            <div className="text-xs text-stone-500">{k.label}</div>
            <div
              className={clsx(
                'tabular mt-0.5 text-lg font-semibold',
                k.tono === 'red' && 'text-red-700',
                k.tono === 'green' && 'text-brand-800',
              )}
            >
              {formatear(k.valor, k.tipo)}
            </div>
          </div>
        ))}
      </div>
      {r.tablas.map((t) => (
        <div key={t.titulo} className="card mb-4">
          <h3 className="border-b border-stone-200 px-4 py-2.5 text-sm font-semibold">
            {t.titulo} <span className="font-normal text-stone-500">· {t.filas.length}</span>
          </h3>
          {!t.filas.length ? (
            <Empty>Sin datos para los filtros seleccionados.</Empty>
          ) : (
            <div className="max-h-[32rem] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 z-[1] bg-stone-50 text-xs text-stone-500 uppercase">
                  <tr>
                    {t.columnas.map((c) => (
                      <th key={c.key} className={clsx('px-3 py-2 font-medium whitespace-nowrap', NUM.includes(c.tipo) ? 'text-right' : 'text-left')}>
                        {c.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {t.filas.map((f, i) => (
                    <tr key={i} className="hover:bg-stone-50">
                      {t.columnas.map((c) => (
                        <td key={c.key} className={clsx('px-3 py-1.5', NUM.includes(c.tipo) && 'tabular text-right whitespace-nowrap')}>
                          {formatear(f[c.key], c.tipo)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
                {t.totales && (
                  <tfoot className="sticky bottom-0 bg-white font-semibold">
                    <tr className="border-t-2 border-stone-300">
                      {t.columnas.map((c) => (
                        <td key={c.key} className={clsx('px-3 py-2', NUM.includes(c.tipo) && 'tabular text-right whitespace-nowrap')}>
                          {formatear(t.totales![c.key], c.tipo)}
                        </td>
                      ))}
                    </tr>
                  </tfoot>
                )}
              </table>
            </div>
          )}
        </div>
      ))}
      {r.nota && <p className="text-xs text-stone-500">{r.nota}</p>}
    </>
  )
}

export function ReportesPage() {
  const rol = useAuth((s) => s.user?.rol)
  const [params, setParams] = useSearchParams()
  const { data: catalogo } = useQuery({
    queryKey: ['reportes', 'catalogo'],
    queryFn: async () => (await api.get<Meta[]>('/reportes/catalogo')).data,
    staleTime: Infinity,
  })
  const { data: zonas } = useZonas()
  const { data: cobradores } = useCobradores(rol !== 'COBRADOR')
  const clave = params.get('r') ?? 'cartera'
  const meta = catalogo?.find((m) => m.clave === clave) ?? catalogo?.[0]
  const [f, setF] = useState({ desde: inicioMes(), hasta: hoy(), cobrador_id: '', zona_id: '', estado: '', dias: '7', limite: '20' })

  const query = meta
    ? Object.fromEntries(
        Object.entries({
          desde: meta.fechas ? f.desde : '',
          hasta: meta.fechas ? f.hasta : '',
          cobrador_id: f.cobrador_id,
          zona_id: f.zona_id,
          estado: meta.estado ? f.estado : '',
          dias: meta.dias ? f.dias : '',
          limite: meta.limite ? f.limite : '',
        }).filter(([, v]) => v !== ''),
      )
    : {}
  const { data: rep, isFetching, error } = useQuery({
    queryKey: ['reporte', meta?.clave, query],
    queryFn: async () => (await api.get<Reporte>(`/reportes/${meta!.clave}`, { params: query })).data,
    enabled: !!meta,
    placeholderData: keepPreviousData,
  })
  const qs = new URLSearchParams(query as Record<string, string>).toString()
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const atajo = (desde: string, hasta: string) => setF({ ...f, desde, hasta })
  const d = (n: number) => new Date(Date.now() - n * 86_400_000).toLocaleDateString('en-CA', { timeZone: 'America/Lima' })

  return (
    <>
      <PageHeader title="Reportes" subtitle="Filtre y exporte a PDF o Excel" />
      <div className="grid gap-4 lg:grid-cols-[220px_1fr]">
        <nav className="card h-fit p-2">
          {catalogo?.map((m) => (
            <button
              key={m.clave}
              onClick={() => setParams({ r: m.clave })}
              className={clsx(
                'block w-full rounded-md px-3 py-2 text-left text-sm',
                meta?.clave === m.clave ? 'bg-brand-50 font-medium text-brand-900' : 'text-stone-700 hover:bg-stone-50',
              )}
            >
              {m.titulo}
              <span className="block text-xs font-normal text-stone-500">{m.descripcion}</span>
            </button>
          ))}
        </nav>
        <div className="min-w-0">
          <div className="card mb-4 flex flex-wrap items-end gap-3 p-4">
            {meta?.fechas && (
              <>
                <Field label="Desde">
                  <input type="date" className="input" value={f.desde} max={f.hasta} onChange={set('desde')} />
                </Field>
                <Field label="Hasta">
                  <input type="date" className="input" value={f.hasta} min={f.desde} onChange={set('hasta')} />
                </Field>
                <div className="flex gap-1 pb-0.5">
                  <Button size="sm" variant="ghost" onClick={() => atajo(hoy(), hoy())}>
                    Hoy
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => atajo(d(6), hoy())}>
                    7 días
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => atajo(inicioMes(), hoy())}>
                    Mes
                  </Button>
                </div>
              </>
            )}
            {meta?.dias && (
              <Field label="Horizonte">
                <select className="input" value={f.dias} onChange={set('dias')}>
                  <option value="7">Próximos 7 días</option>
                  <option value="30">Próximos 30 días</option>
                </select>
              </Field>
            )}
            {meta?.limite && (
              <Field label="Mostrar">
                <select className="input" value={f.limite} onChange={set('limite')}>
                  <option value="10">Top 10</option>
                  <option value="20">Top 20</option>
                  <option value="50">Top 50</option>
                </select>
              </Field>
            )}
            {rol !== 'COBRADOR' && (
              <Field label="Cobrador">
                <select className="input" value={f.cobrador_id} onChange={set('cobrador_id')}>
                  <option value="">Todos</option>
                  {cobradores?.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.nombre}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field label="Zona">
              <select className="input" value={f.zona_id} onChange={set('zona_id')}>
                <option value="">Todas</option>
                {zonas?.map((z) => (
                  <option key={z.id} value={z.id}>
                    {z.nombre}
                  </option>
                ))}
              </select>
            </Field>
            {meta?.estado && (
              <Field label="Estado">
                <select className="input" value={f.estado} onChange={set('estado')}>
                  <option value="">Activos</option>
                  <option value="VIGENTE">Vigente</option>
                  <option value="EN_MORA">En mora</option>
                  <option value="VENCIDO">Vencido</option>
                  <option value="CANCELADO">Cancelado</option>
                  <option value="REFINANCIADO">Refinanciado</option>
                  <option value="CASTIGADO">Castigado</option>
                </select>
              </Field>
            )}
            <div className="ml-auto flex gap-2">
              <Button variant="secondary" disabled={!meta} onClick={() => descargar(`/reportes/${meta!.clave}?formato=pdf&${qs}`, `${meta!.clave}.pdf`, true)}>
                <FileText className="size-4" /> PDF
              </Button>
              <Button variant="secondary" disabled={!meta} onClick={() => descargar(`/reportes/${meta!.clave}?formato=xlsx&${qs}`, `${meta!.clave}.xlsx`, false)}>
                <FileSpreadsheet className="size-4" /> Excel
              </Button>
            </div>
          </div>
          {error ? (
            <Empty>{errorMessage(error)}</Empty>
          ) : !rep ? (
            <Spinner />
          ) : (
            <div className={clsx(isFetching && 'opacity-60 transition-opacity')}>
              <div className="mb-3">
                <h2 className="text-lg font-semibold">{rep.titulo}</h2>
                <p className="text-sm text-stone-500">{rep.subtitulo}</p>
              </div>
              <ReporteView r={rep} />
            </div>
          )}
        </div>
      </div>
    </>
  )
}
