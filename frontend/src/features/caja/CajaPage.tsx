import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowLeftRight, FileText, Lock, MinusCircle, Unlock } from 'lucide-react'
import { useMemo, useState } from 'react'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { downloadPdf } from '@/api/hooks'
import type { CajaActual, CajaSesion, CajaSesionDetalle, CategoriaGasto, Denominacion, MedioPago, Page } from '@/api/types'
import { Badge, Button, Empty, Field, Modal, PageHeader, Pagination, Spinner, Stat } from '@/components/ui'
import { fecha, fechaHora, money } from '@/lib/format'
import { useAuth } from '@/stores/auth'

const MEDIOS: MedioPago[] = ['EFECTIVO', 'YAPE', 'PLIN', 'TRANSFERENCIA']
const CONCEPTO: Record<string, string> = {
  INGRESO_PAGO: 'Cobranza',
  INGRESO_TRANSFERENCIA: 'Transferencias recibidas',
  INGRESO_AJUSTE: 'Ajustes (ingreso)',
  EGRESO_DESEMBOLSO: 'Desembolsos',
  EGRESO_GASTO: 'Gastos',
  EGRESO_TRANSFERENCIA: 'Transferencias enviadas',
  EGRESO_ANULACION: 'Anulaciones',
  EGRESO_AJUSTE: 'Ajustes (egreso)',
}

const pdfCierre = (id: number) =>
  downloadPdf(`/caja/sesiones/${id}/cierre.pdf`, `cierre_caja_${id}.pdf`, true).catch((e) => toast.error(errorMessage(e)))

function useInvalidate() {
  const qc = useQueryClient()
  return () => {
    qc.invalidateQueries({ queryKey: ['caja'] })
  }
}

function Apertura({ pendientes, monto }: { pendientes: number; monto: string }) {
  const inv = useInvalidate()
  const [inicial, setInicial] = useState('0')
  const abrir = useMutation({
    mutationFn: async () => (await api.post('/caja/abrir', { monto_inicial: inicial || '0' })).data,
    onSuccess: () => {
      toast.success('Caja abierta')
      inv()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="card mx-auto max-w-md p-6">
      <h2 className="mb-1 text-lg font-semibold">Abrir caja</h2>
      <p className="mb-4 text-sm text-stone-500">Ingrese el efectivo con el que inicia el día.</p>
      {pendientes > 0 && (
        <div className="mb-4 rounded bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Tiene {pendientes} movimiento(s) registrados sin caja abierta (neto {money(monto)}). Se incorporarán a esta caja al abrirla.
        </div>
      )}
      <Field label="Monto inicial en efectivo (S/)">
        <input className="input tabular text-xl" type="number" step="0.10" min="0" value={inicial} onChange={(e) => setInicial(e.target.value)} />
      </Field>
      <Button className="mt-4 w-full" loading={abrir.isPending} onClick={() => abrir.mutate()}>
        <Unlock className="size-4" /> Abrir caja
      </Button>
    </div>
  )
}

function GastoModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const inv = useInvalidate()
  const rol = useAuth((s) => s.user?.rol)
  const { data: cats } = useQuery({
    queryKey: ['config', 'categorias-gasto'],
    queryFn: async () => (await api.get<CategoriaGasto[]>('/config/categorias-gasto')).data,
    enabled: open,
  })
  const [f, setF] = useState({ concepto: 'GASTO', tipo: 'EGRESO', medio: 'EFECTIVO', monto: '', categoria_id: '', glosa: '' })
  const guardar = useMutation({
    mutationFn: async () =>
      (
        await api.post('/caja/movimientos', {
          ...f,
          tipo: f.concepto === 'GASTO' ? 'EGRESO' : f.tipo,
          categoria_id: f.concepto === 'GASTO' ? Number(f.categoria_id) || null : null,
        })
      ).data,
    onSuccess: () => {
      toast.success('Movimiento registrado')
      inv()
      setF({ ...f, monto: '', glosa: '' })
      onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <Modal open={open} onClose={onClose} title="Registrar gasto">
      <div className="grid gap-3 sm:grid-cols-2">
        {rol === 'ADMIN' && (
          <Field label="Tipo">
            <select className="input" value={f.concepto} onChange={set('concepto')}>
              <option value="GASTO">Gasto</option>
              <option value="AJUSTE">Ajuste de caja</option>
            </select>
          </Field>
        )}
        {f.concepto === 'AJUSTE' ? (
          <Field label="Sentido">
            <select className="input" value={f.tipo} onChange={set('tipo')}>
              <option value="INGRESO">Ingreso</option>
              <option value="EGRESO">Egreso</option>
            </select>
          </Field>
        ) : (
          <Field label="Categoría *">
            <select className="input" value={f.categoria_id} onChange={set('categoria_id')}>
              <option value="">Seleccione…</option>
              {cats?.filter((c) => c.activo).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Medio">
          <select className="input" value={f.medio} onChange={set('medio')}>
            {MEDIOS.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </Field>
        <Field label="Monto (S/) *">
          <input className="input tabular" type="number" step="0.10" min="0" value={f.monto} onChange={set('monto')} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Detalle *">
            <input className="input" value={f.glosa} onChange={set('glosa')} placeholder="Ej.: movilidad, útiles de oficina" />
          </Field>
        </div>
      </div>
      <div className="mt-4 flex justify-end">
        <Button
          disabled={!(Number(f.monto) > 0) || f.glosa.trim().length < 3 || (f.concepto === 'GASTO' && !f.categoria_id)}
          loading={guardar.isPending}
          onClick={() => guardar.mutate()}
        >
          Registrar
        </Button>
      </div>
    </Modal>
  )
}

function TransferirModal({ open, onClose, miSesion }: { open: boolean; onClose: () => void; miSesion: number }) {
  const inv = useInvalidate()
  const { data: abiertas } = useQuery({
    queryKey: ['caja', 'abiertas'],
    queryFn: async () => (await api.get<CajaSesion[]>('/caja/abiertas')).data,
    enabled: open,
  })
  const [destino, setDestino] = useState('')
  const [monto, setMonto] = useState('')
  const [glosa, setGlosa] = useState('')
  const enviar = useMutation({
    mutationFn: async () => api.post('/caja/transferir', { sesion_destino_id: Number(destino), monto, glosa }),
    onSuccess: () => {
      toast.success('Transferencia registrada')
      inv()
      setMonto('')
      setGlosa('')
      onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const otras = abiertas?.filter((s) => s.id !== miSesion) ?? []
  return (
    <Modal open={open} onClose={onClose} title="Transferir efectivo a otra caja">
      {abiertas && !otras.length ? (
        <Empty>No hay otras cajas abiertas.</Empty>
      ) : (
        <div className="space-y-3">
          <Field label="Caja destino">
            <select className="input" value={destino} onChange={(e) => setDestino(e.target.value)}>
              <option value="">Seleccione…</option>
              {otras.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.caja.nombre} ({s.usuario.nombre})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Monto en efectivo (S/)">
            <input className="input tabular" type="number" step="0.10" min="0" value={monto} onChange={(e) => setMonto(e.target.value)} />
          </Field>
          <Field label="Detalle">
            <input className="input" value={glosa} onChange={(e) => setGlosa(e.target.value)} placeholder="Ej.: entrega de cobranza, sencillo" />
          </Field>
          <div className="flex justify-end">
            <Button disabled={!destino || !(Number(monto) > 0)} loading={enviar.isPending} onClick={() => enviar.mutate()}>
              Transferir
            </Button>
          </div>
        </div>
      )}
    </Modal>
  )
}

export function CierreModal({ sesion, onClose }: { sesion: CajaSesionDetalle | null; onClose: () => void }) {
  const inv = useInvalidate()
  const { data: denoms } = useQuery({
    queryKey: ['config', 'denominaciones'],
    queryFn: async () => (await api.get<Denominacion[]>('/config/denominaciones')).data,
    enabled: !!sesion,
  })
  const [cant, setCant] = useState<Record<string, string>>({})
  const [dig, setDig] = useState({ contado_yape: '', contado_plin: '', contado_transferencia: '' })
  const [obs, setObs] = useState('')
  const activas = (denoms ?? []).filter((d) => d.activo).sort((a, b) => Number(b.valor) - Number(a.valor))
  const efectivo = activas.reduce((s, d) => s + Number(d.valor) * (Number(cant[d.valor]) || 0), 0)
  const esp = sesion?.resumen.esperado
  const contado = efectivo + Number(dig.contado_yape || 0) + Number(dig.contado_plin || 0) + Number(dig.contado_transferencia || 0)
  const esperadoTotal = esp ? MEDIOS.reduce((s, m) => s + Number(esp[m]), 0) : 0
  const diferencia = Math.round((contado - esperadoTotal) * 100) / 100

  const cerrar = useMutation({
    mutationFn: async () =>
      (
        await api.post<CajaSesionDetalle>(`/caja/sesiones/${sesion!.id}/cerrar`, {
          denominaciones: activas
            .filter((d) => Number(cant[d.valor]) > 0)
            .map((d) => ({ valor: d.valor, cantidad: Number(cant[d.valor]) })),
          contado_yape: dig.contado_yape || '0',
          contado_plin: dig.contado_plin || '0',
          contado_transferencia: dig.contado_transferencia || '0',
          observacion: obs || null,
        })
      ).data,
    onSuccess: (s) => {
      toast.success('Caja cerrada')
      inv()
      setCant({})
      onClose()
      pdfCierre(s.id)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  if (!sesion || !esp) return null
  return (
    <Modal open onClose={onClose} title={`Cerrar caja · ${sesion.caja.nombre}`} wide>
      <div className="grid gap-6 md:grid-cols-2">
        <div>
          <h3 className="mb-2 text-sm font-medium">Conteo de efectivo</h3>
          <table className="w-full text-sm">
            <tbody className="tabular divide-y divide-stone-100">
              {activas.map((d) => (
                <tr key={d.valor}>
                  <td className="py-1 pr-2 text-right">{money(d.valor)}</td>
                  <td className="py-1 text-stone-400">×</td>
                  <td className="w-24 py-1">
                    <input
                      className="input py-1 text-right"
                      type="number"
                      min="0"
                      inputMode="numeric"
                      value={cant[d.valor] ?? ''}
                      onChange={(e) => setCant({ ...cant, [d.valor]: e.target.value })}
                    />
                  </td>
                  <td className="py-1 pl-3 text-right">{money(Number(d.valor) * (Number(cant[d.valor]) || 0))}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="font-semibold">
                <td colSpan={3} className="pt-2 text-right">
                  Total efectivo
                </td>
                <td className="tabular pt-2 text-right">{money(efectivo)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        <div className="space-y-3">
          <h3 className="text-sm font-medium">Medios digitales (según app/banco)</h3>
          {(['YAPE', 'PLIN', 'TRANSFERENCIA'] as const).map((m) => {
            const k = `contado_${m.toLowerCase()}` as keyof typeof dig
            return (
              <Field key={m} label={`${m} · sistema ${money(esp[m])}`}>
                <input className="input tabular" type="number" step="0.10" min="0" value={dig[k]} onChange={(e) => setDig({ ...dig, [k]: e.target.value })} />
              </Field>
            )
          })}
          <table className="tabular w-full text-sm">
            <thead className="text-xs text-stone-500">
              <tr>
                <th className="text-left font-medium" />
                <th className="text-right font-medium">Sistema</th>
                <th className="text-right font-medium">Contado</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Efectivo</td>
                <td className="text-right">{money(esp.EFECTIVO)}</td>
                <td className="text-right">{money(efectivo)}</td>
              </tr>
              <tr>
                <td>Total</td>
                <td className="text-right">{money(esperadoTotal)}</td>
                <td className="text-right">{money(contado)}</td>
              </tr>
            </tbody>
          </table>
          <div
            className={clsx(
              'rounded-md px-3 py-2 text-center font-semibold',
              diferencia < 0 ? 'bg-red-50 text-red-800' : diferencia > 0 ? 'bg-blue-50 text-blue-800' : 'bg-green-50 text-green-800',
            )}
          >
            {diferencia < 0 ? 'Faltante' : diferencia > 0 ? 'Sobrante' : 'Cuadra'} {money(diferencia)}
          </div>
          <Field label={diferencia !== 0 ? 'Observación (explique la diferencia) *' : 'Observación'}>
            <textarea className="input" rows={2} value={obs} onChange={(e) => setObs(e.target.value)} />
          </Field>
          <Button
            className="w-full"
            variant="danger"
            disabled={diferencia !== 0 && obs.trim().length < 5}
            loading={cerrar.isPending}
            onClick={() => cerrar.mutate()}
          >
            <Lock className="size-4" /> Cerrar caja
          </Button>
        </div>
      </div>
    </Modal>
  )
}

function SesionAbierta({ s }: { s: CajaSesionDetalle }) {
  const [gasto, setGasto] = useState(false)
  const [transf, setTransf] = useState(false)
  const [cierre, setCierre] = useState(false)
  const r = s.resumen
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-stone-600">
          <Badge tone="green">Abierta</Badge> desde {fechaHora(s.apertura_at)} · inicial {money(s.monto_inicial)}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => setGasto(true)}>
            <MinusCircle className="size-4" /> Gasto
          </Button>
          <Button variant="secondary" onClick={() => setTransf(true)}>
            <ArrowLeftRight className="size-4" /> Transferir
          </Button>
          <Button variant="secondary" onClick={() => pdfCierre(s.id)}>
            <FileText className="size-4" /> Reporte
          </Button>
          <Button variant="danger" onClick={() => setCierre(true)}>
            <Lock className="size-4" /> Cerrar caja
          </Button>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Efectivo en caja" value={money(r.esperado.EFECTIVO)} tone="green" />
        <Stat label="Yape / Plin" value={money(Number(r.esperado.YAPE) + Number(r.esperado.PLIN))} />
        <Stat label="Transferencias" value={money(r.esperado.TRANSFERENCIA)} />
        <Stat label="Cobranza del día" value={money(r.por_concepto.INGRESO_PAGO ?? 0)} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_300px]">
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
              <tr>
                <th className="px-4 py-2 font-medium">Hora</th>
                <th className="px-4 py-2 font-medium">Concepto</th>
                <th className="px-4 py-2 font-medium">Detalle</th>
                <th className="px-4 py-2 font-medium">Medio</th>
                <th className="px-4 py-2 text-right font-medium">Monto</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {[...s.movimientos].reverse().map((m) => (
                <tr key={m.id}>
                  <td className="tabular px-4 py-2 whitespace-nowrap">{fechaHora(m.fecha).slice(-5)}</td>
                  <td className="px-4 py-2">{m.concepto}</td>
                  <td className="px-4 py-2">{m.glosa}</td>
                  <td className="px-4 py-2">{m.medio}</td>
                  <td className={clsx('tabular px-4 py-2 text-right font-medium', m.tipo === 'EGRESO' ? 'text-red-700' : 'text-brand-800')}>
                    {m.tipo === 'EGRESO' ? '−' : '+'}
                    {money(m.monto)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!s.movimientos.length && <Empty>Sin movimientos todavía.</Empty>}
        </div>
        <div className="card h-fit p-4 text-sm">
          <h3 className="mb-2 font-medium">Resumen</h3>
          <dl className="tabular grid grid-cols-[1fr_auto] gap-y-1">
            <dt className="text-stone-500">Monto inicial</dt>
            <dd className="text-right">{money(s.monto_inicial)}</dd>
            {Object.entries(r.por_concepto).map(([k, v]) => (
              <Row key={k} k={k} v={v} />
            ))}
            <dt className="border-t border-stone-200 pt-1 font-medium">Total en caja</dt>
            <dd className="border-t border-stone-200 pt-1 text-right font-semibold">
              {money(MEDIOS.reduce((acc, m) => acc + Number(r.esperado[m]), 0))}
            </dd>
          </dl>
        </div>
      </div>
      <GastoModal open={gasto} onClose={() => setGasto(false)} />
      <TransferirModal open={transf} onClose={() => setTransf(false)} miSesion={s.id} />
      <CierreModal sesion={cierre ? s : null} onClose={() => setCierre(false)} />
    </>
  )
}

function Row({ k, v }: { k: string; v: string }) {
  const egreso = k.startsWith('EGRESO')
  return (
    <>
      <dt className="text-stone-500">
        {egreso ? '(−)' : '(+)'} {CONCEPTO[k] ?? k}
      </dt>
      <dd className={clsx('text-right', egreso && 'text-red-700')}>{money(v)}</dd>
    </>
  )
}

function Historial() {
  const rol = useAuth((s) => s.user?.rol)
  const [page, setPage] = useState(1)
  const [ver, setVer] = useState<number | null>(null)
  const { data, isLoading } = useQuery({
    queryKey: ['caja', 'sesiones', page],
    queryFn: async () => (await api.get<Page<CajaSesion>>('/caja/sesiones', { params: { page, size: 15 } })).data,
    placeholderData: keepPreviousData,
  })
  const { data: det } = useQuery({
    queryKey: ['caja', 'sesion', ver],
    queryFn: async () => (await api.get<CajaSesionDetalle>(`/caja/sesiones/${ver}`)).data,
    enabled: !!ver,
  })
  const [cerrar, setCerrar] = useState(false)
  const puedeCerrarAjena = rol === 'ADMIN' || rol === 'CAJERO'
  return (
    <div className="card mt-6">
      <h2 className="border-b border-stone-200 px-4 py-3 font-medium">Historial de cajas</h2>
      {isLoading ? (
        <Spinner />
      ) : !data?.items.length ? (
        <Empty>Sin cajas registradas.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
              <tr>
                <th className="px-4 py-2 font-medium">N.º</th>
                <th className="px-4 py-2 font-medium">Fecha</th>
                <th className="px-4 py-2 font-medium">Caja</th>
                <th className="px-4 py-2 font-medium">Estado</th>
                <th className="px-4 py-2 text-right font-medium">Contado</th>
                <th className="px-4 py-2 text-right font-medium">Diferencia</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {data.items.map((s) => {
                const contado =
                  s.contado_efectivo === null
                    ? null
                    : Number(s.contado_efectivo) + Number(s.contado_yape) + Number(s.contado_plin) + Number(s.contado_transferencia)
                return (
                  <tr key={s.id}>
                    <td className="px-4 py-2">{s.id}</td>
                    <td className="px-4 py-2">{fecha(s.fecha)}</td>
                    <td className="px-4 py-2">
                      {s.caja.nombre}
                      <div className="text-xs text-stone-500">{s.usuario.nombre}</div>
                    </td>
                    <td className="px-4 py-2">
                      <Badge tone={s.estado === 'ABIERTA' ? 'green' : 'gray'}>{s.estado === 'ABIERTA' ? 'Abierta' : 'Cerrada'}</Badge>
                    </td>
                    <td className="tabular px-4 py-2 text-right">{contado === null ? '—' : money(contado)}</td>
                    <td
                      className={clsx(
                        'tabular px-4 py-2 text-right font-medium',
                        Number(s.diferencia) < 0 && 'text-red-700',
                        Number(s.diferencia) > 0 && 'text-blue-700',
                      )}
                    >
                      {s.diferencia === null ? '—' : money(s.diferencia)}
                    </td>
                    <td className="px-4 py-2 text-right whitespace-nowrap">
                      <Button variant="ghost" size="sm" onClick={() => pdfCierre(s.id)}>
                        PDF
                      </Button>
                      {s.estado === 'ABIERTA' && puedeCerrarAjena && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            setVer(s.id)
                            setCerrar(true)
                          }}
                        >
                          Cerrar
                        </Button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {data && <Pagination page={data.page} size={data.size} total={data.total} onPage={setPage} />}
      <CierreModal
        sesion={cerrar && det ? det : null}
        onClose={() => {
          setCerrar(false)
          setVer(null)
        }}
      />
    </div>
  )
}

export function CajaPage() {
  const { data, isLoading } = useQuery({
    queryKey: ['caja', 'actual'],
    queryFn: async () => (await api.get<CajaActual>('/caja/actual')).data,
  })
  const titulo = useMemo(() => (data?.sesion ? data.sesion.caja.nombre : 'Caja'), [data])
  return (
    <>
      <PageHeader title={titulo} subtitle="Apertura, gastos, transferencias y arqueo de cierre" />
      {isLoading || !data ? (
        <Spinner />
      ) : data.sesion ? (
        <SesionAbierta s={data.sesion} />
      ) : (
        <Apertura pendientes={data.pendientes} monto={data.pendientes_monto} />
      )}
      <Historial />
    </>
  )
}
