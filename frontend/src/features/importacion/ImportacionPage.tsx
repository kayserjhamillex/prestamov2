import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertTriangle, CheckCircle2, FileUp, XCircle } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { useCobradores, useZonas } from '@/api/hooks'
import { Button, Empty, Field, Modal, PageHeader, Stat } from '@/components/ui'
import { fechaHora, money } from '@/lib/format'

interface Fila {
  fila: number
  nombre: string
  grupo: string
  frecuencia: string
  n_cuotas: number | null
  cuota: string | null
  saldo: string | null
  mora_excel: string | null
  celular: string | null
  referencia: string | null
  zona: string | null
  observacion: string | null
  incluir: boolean
  pagadas: number | null
  restantes: number | null
  cliente_existente_id: number | null
  errores: string[]
  advertencias: string[]
}
interface Resumen {
  total: number
  incluidas: number
  con_error: number
  con_advertencia: number
  saldo: string
}
interface Preview {
  meta: { archivo: string; hoja_cartera: string; hojas_contactos: string[]; contactos: number; fecha_excel: string | null }
  resumen: Resumen
  filas: Fila[]
}

type Filtro = 'todas' | 'error' | 'advertencia' | 'excluidas'
const manana = () => new Date(Date.now() + 86_400_000).toLocaleDateString('en-CA', { timeZone: 'America/Lima' })

export function ImportacionPage() {
  const qc = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [filas, setFilas] = useState<Fila[]>([])
  const [resumen, setResumen] = useState<Resumen | null>(null)
  const [sucio, setSucio] = useState(false)
  const [filtro, setFiltro] = useState<Filtro>('todas')
  const [sel, setSel] = useState<Set<number>>(new Set())
  const [zonaBloque, setZonaBloque] = useState('')
  const [inicio, setInicio] = useState(manana())
  const [cobrador, setCobrador] = useState('')
  const [confirmar, setConfirmar] = useState(false)
  const [resultado, setResultado] = useState<Record<string, string> | null>(null)
  const { data: zonas } = useZonas()
  const { data: cobradores } = useCobradores()
  const { data: historial } = useQuery({
    queryKey: ['importacion', 'historial'],
    queryFn: async () =>
      (await api.get<{ id: number; archivo: string; fecha: string; filas_archivo: number; filas_importadas: number; resumen: Record<string, string> }[]>('/importacion/historial')).data,
  })

  const subir = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData()
      fd.append('archivo', file)
      return (await api.post<Preview>('/importacion/previsualizar', fd)).data
    },
    onSuccess: (p) => {
      setPreview(p)
      setFilas(p.filas)
      setResumen(p.resumen)
      setResultado(null)
      setSel(new Set())
      setSucio(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const validar = useMutation({
    mutationFn: async (fs: Fila[]) => (await api.post<{ resumen: Resumen; filas: Fila[] }>('/importacion/validar', { filas: fs })).data,
    onSuccess: (r) => {
      setFilas(r.filas)
      setResumen(r.resumen)
      setSucio(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  // Revalida en el servidor (misma regla que al importar) un momento después de cada cambio.
  useEffect(() => {
    if (!sucio) return
    const t = setTimeout(() => validar.mutate(filas), 700)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filas, sucio])

  const importar = useMutation({
    mutationFn: async () =>
      (
        await api.post<Record<string, string>>('/importacion/confirmar', {
          filas,
          archivo: preview?.meta.archivo ?? 'excel.xlsx',
          fecha_inicio: inicio,
          cobrador_id: cobrador ? Number(cobrador) : null,
        })
      ).data,
    onSuccess: (r) => {
      setResultado(r)
      setPreview(null)
      setFilas([])
      setConfirmar(false)
      qc.invalidateQueries()
      toast.success(`Se importaron ${r.creditos} créditos`)
    },
    onError: (e) => {
      setConfirmar(false)
      toast.error(errorMessage(e))
    },
  })

  const editar = (fila: number, cambios: Partial<Fila>) => {
    setFilas((fs) => fs.map((f) => (f.fila === fila ? { ...f, ...cambios } : f)))
    setSucio(true)
  }
  const visibles = useMemo(
    () =>
      filas.filter((f) =>
        filtro === 'error' ? f.errores.length : filtro === 'advertencia' ? f.advertencias.length && !f.errores.length : filtro === 'excluidas' ? !f.incluir : true,
      ),
    [filas, filtro],
  )
  const asignarZona = () => {
    setFilas((fs) => fs.map((f) => (sel.has(f.fila) ? { ...f, zona: zonaBloque || null } : f)))
    setSucio(true)
    toast.success(`Zona asignada a ${sel.size} fila(s)`)
  }
  const nuevasZonas = new Set(
    filas.filter((f) => f.incluir && f.zona && !zonas?.some((z) => z.nombre.toUpperCase() === f.zona!.toUpperCase())).map((f) => f.zona!.toUpperCase()),
  )
  const puedeImportar = !!resumen && resumen.incluidas > 0 && resumen.con_error === 0 && !sucio && !validar.isPending

  return (
    <>
      <PageHeader title="Importar cartera desde Excel" subtitle="Migre los créditos vigentes del Excel actual, revisando cada fila antes de confirmar" />

      {resultado && (
        <div className="card mb-4 flex flex-wrap items-center justify-between gap-3 border-green-300 bg-green-50 p-4 text-sm text-green-900">
          <span className="inline-flex items-center gap-2">
            <CheckCircle2 className="size-5" />
            Importación completada: {resultado.creditos} créditos, {resultado.clientes} clientes nuevos
            {Number(resultado.clientes_existentes) > 0 && `, ${resultado.clientes_existentes} existentes`}, saldo {money(resultado.saldo)}.
          </span>
          <Link to="/creditos">
            <Button variant="secondary" size="sm">
              Ver créditos
            </Button>
          </Link>
        </div>
      )}

      {!preview ? (
        <div className="card p-8 text-center">
          <FileUp className="mx-auto mb-3 size-10 text-stone-400" />
          <p className="mb-1 font-medium">Seleccione el Excel de cartera (.xlsx)</p>
          <p className="mx-auto mb-4 max-w-xl text-sm text-stone-500">
            Se lee la hoja con columnas «NOMBRE Y APELLIDOS» y «SALDO ACTUAL» (si hay varias, la de fecha más reciente) y se cruzan teléfono y
            referencia con las hojas de contactos. Nada se guarda hasta que confirme.
          </p>
          <input
            ref={input}
            type="file"
            accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) subir.mutate(f)
              e.target.value = ''
            }}
          />
          <Button loading={subir.isPending} onClick={() => input.current?.click()}>
            <FileUp className="size-4" /> Elegir archivo
          </Button>
        </div>
      ) : (
        <>
          <div className="mb-3 text-sm text-stone-600">
            <strong>{preview.meta.archivo}</strong> · hoja «{preview.meta.hoja_cartera}»
            {preview.meta.fecha_excel && ` del ${preview.meta.fecha_excel.split('-').reverse().join('/')}`} · contactos de{' '}
            {preview.meta.hojas_contactos.join(', ') || 'ninguna hoja'} ({preview.meta.contactos})
          </div>
          {resumen && (
            <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
              <Stat label="Filas leídas" value={resumen.total} />
              <Stat label="A importar" value={resumen.incluidas} tone="green" />
              <Stat label="Con error (incluidas)" value={resumen.con_error} tone={resumen.con_error ? 'red' : undefined} />
              <Stat label="Con advertencia" value={resumen.con_advertencia} />
              <Stat label="Saldo a migrar" value={money(resumen.saldo)} />
            </div>
          )}

          <div className="card mb-4 flex flex-wrap items-end gap-3 p-4">
            <div className="flex rounded-md border border-stone-300 p-0.5 text-sm">
              {(
                [
                  ['todas', 'Todas'],
                  ['error', 'Con error'],
                  ['advertencia', 'Advertencias'],
                  ['excluidas', 'Excluidas'],
                ] as [Filtro, string][]
              ).map(([k, l]) => (
                <button key={k} onClick={() => setFiltro(k)} className={clsx('rounded px-3 py-1.5', filtro === k ? 'bg-brand-800 text-white' : 'text-stone-600')}>
                  {l}
                </button>
              ))}
            </div>
            <Field label={`Zona para ${sel.size} seleccionada(s)`}>
              <input className="input" list="zonas-imp" value={zonaBloque} onChange={(e) => setZonaBloque(e.target.value.toUpperCase())} placeholder="Elegir o escribir" />
            </Field>
            <Button variant="secondary" disabled={!sel.size} onClick={asignarZona}>
              Asignar zona
            </Button>
            <div className="ml-auto flex items-end gap-3">
              <Field label="Primera cuota a cobrar">
                <input type="date" className="input" value={inicio} onChange={(e) => setInicio(e.target.value)} />
              </Field>
              <Field label="Cobrador asignado">
                <select className="input" value={cobrador} onChange={(e) => setCobrador(e.target.value)}>
                  <option value="">Sin asignar</option>
                  {cobradores?.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.nombre}
                    </option>
                  ))}
                </select>
              </Field>
              <Button variant="ghost" onClick={() => setPreview(null)}>
                Cancelar
              </Button>
              <Button disabled={!puedeImportar} loading={validar.isPending} onClick={() => setConfirmar(true)}>
                Importar {resumen?.incluidas ?? ''}
              </Button>
            </div>
          </div>
          <datalist id="zonas-imp">
            {zonas?.map((z) => (
              <option key={z.id} value={z.nombre} />
            ))}
          </datalist>

          <div className="card overflow-x-auto">
            {!visibles.length ? (
              <Empty>No hay filas en esta vista.</Empty>
            ) : (
              <table className="w-full text-sm">
                <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
                  <tr>
                    <th className="px-2 py-2">
                      <input
                        type="checkbox"
                        aria-label="Seleccionar visibles"
                        checked={visibles.length > 0 && visibles.every((f) => sel.has(f.fila))}
                        onChange={(e) => setSel(e.target.checked ? new Set(visibles.map((f) => f.fila)) : new Set())}
                      />
                    </th>
                    <th className="px-2 py-2 font-medium">Importar</th>
                    <th className="px-2 py-2 font-medium">Fila</th>
                    <th className="px-2 py-2 font-medium">Cliente</th>
                    <th className="px-2 py-2 font-medium">Frecuencia</th>
                    <th className="px-2 py-2 font-medium">Plazo</th>
                    <th className="px-2 py-2 font-medium">Cuota</th>
                    <th className="px-2 py-2 font-medium">Saldo</th>
                    <th className="px-2 py-2 font-medium">Pagadas / restan</th>
                    <th className="px-2 py-2 font-medium">Celular</th>
                    <th className="px-2 py-2 font-medium">Zona</th>
                    <th className="px-2 py-2 font-medium">Revisión</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {visibles.map((f) => (
                    <tr key={f.fila} className={clsx(!f.incluir && 'bg-stone-50 text-stone-400', f.incluir && f.errores.length > 0 && 'bg-red-50/60')}>
                      <td className="px-2 py-1.5">
                        <input
                          type="checkbox"
                          aria-label={`Seleccionar fila ${f.fila}`}
                          checked={sel.has(f.fila)}
                          onChange={() => {
                            const s = new Set(sel)
                            if (s.has(f.fila)) s.delete(f.fila)
                            else s.add(f.fila)
                            setSel(s)
                          }}
                        />
                      </td>
                      <td className="px-2 py-1.5">
                        <input type="checkbox" aria-label={`Importar fila ${f.fila}`} checked={f.incluir} onChange={(e) => editar(f.fila, { incluir: e.target.checked })} />
                      </td>
                      <td className="tabular px-2 py-1.5 text-xs text-stone-500">{f.fila}</td>
                      <td className="px-2 py-1.5">
                        <input className="input min-w-52 py-1 text-xs" value={f.nombre} onChange={(e) => editar(f.fila, { nombre: e.target.value.toUpperCase() })} />
                        {f.referencia && <div className="mt-0.5 max-w-60 truncate text-xs text-stone-500" title={f.referencia}>Ref.: {f.referencia}</div>}
                      </td>
                      <td className="px-2 py-1.5">
                        <select className="input py-1 text-xs" value={f.frecuencia} onChange={(e) => editar(f.fila, { frecuencia: e.target.value })}>
                          <option value="DIARIO">Diario</option>
                          <option value="SEMANAL">Semanal</option>
                          <option value="QUINCENAL">Quincenal</option>
                        </select>
                        {f.grupo && <div className="mt-0.5 text-xs text-stone-400">{f.grupo}</div>}
                      </td>
                      <td className="px-2 py-1.5">
                        <input
                          className="input w-16 py-1 text-right text-xs"
                          type="number"
                          min="1"
                          value={f.n_cuotas ?? ''}
                          onChange={(e) => editar(f.fila, { n_cuotas: e.target.value ? Number(e.target.value) : null })}
                        />
                      </td>
                      <td className="px-2 py-1.5">
                        <input className="input w-20 py-1 text-right text-xs" type="number" step="0.10" value={f.cuota ?? ''} onChange={(e) => editar(f.fila, { cuota: e.target.value || null })} />
                      </td>
                      <td className="px-2 py-1.5">
                        <input className="input w-24 py-1 text-right text-xs" type="number" step="0.10" value={f.saldo ?? ''} onChange={(e) => editar(f.fila, { saldo: e.target.value || null })} />
                      </td>
                      <td className="tabular px-2 py-1.5 text-center text-xs">{f.restantes !== null ? `${f.pagadas} / ${f.restantes}` : '—'}</td>
                      <td className="px-2 py-1.5">
                        <input className="input w-28 py-1 text-xs" inputMode="numeric" value={f.celular ?? ''} onChange={(e) => editar(f.fila, { celular: e.target.value || null })} />
                      </td>
                      <td className="px-2 py-1.5">
                        <input className="input w-36 py-1 text-xs" list="zonas-imp" value={f.zona ?? ''} onChange={(e) => editar(f.fila, { zona: e.target.value.toUpperCase() || null })} />
                      </td>
                      <td className="max-w-80 px-2 py-1.5 text-xs">
                        {f.errores.map((m) => (
                          <div key={m} className="flex gap-1 text-red-700">
                            <XCircle className="mt-0.5 size-3 shrink-0" /> {m}
                          </div>
                        ))}
                        {f.advertencias.map((m) => (
                          <div key={m} className="flex gap-1 text-amber-700">
                            <AlertTriangle className="mt-0.5 size-3 shrink-0" /> {m}
                          </div>
                        ))}
                        {f.observacion && <div className="text-stone-500">{f.observacion}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      <Modal open={confirmar} onClose={() => setConfirmar(false)} title="Confirmar importación">
        <ul className="mb-4 space-y-1 text-sm text-stone-700">
          <li>
            Se crearán <strong>{resumen?.incluidas}</strong> créditos migrados por un saldo de <strong>{money(resumen?.saldo)}</strong>.
          </li>
          <li>La primera cuota pendiente de cada uno vence el {inicio.split('-').reverse().join('/')}; las cuotas anteriores quedan como pagadas.</li>
          <li>La mora acumulada en el Excel no se migra: el sistema calcula la mora desde esa fecha.</li>
          {nuevasZonas.size > 0 && <li>Se crearán las zonas: {[...nuevasZonas].join(', ')}.</li>}
          <li>Todo se guarda en una sola operación: si algo falla, no se importa nada.</li>
        </ul>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmar(false)}>
            Volver
          </Button>
          <Button loading={importar.isPending} onClick={() => importar.mutate()}>
            Importar ahora
          </Button>
        </div>
      </Modal>

      {!!historial?.length && (
        <div className="card mt-6">
          <h2 className="border-b border-stone-200 px-4 py-3 font-medium">Importaciones anteriores</h2>
          <table className="w-full text-sm">
            <tbody className="divide-y divide-stone-100">
              {historial.map((h) => (
                <tr key={h.id}>
                  <td className="px-4 py-2">{fechaHora(h.fecha)}</td>
                  <td className="px-4 py-2">{h.archivo}</td>
                  <td className="px-4 py-2">
                    {h.filas_importadas} de {h.filas_archivo} filas
                  </td>
                  <td className="tabular px-4 py-2 text-right">{money(h.resumen.saldo)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
