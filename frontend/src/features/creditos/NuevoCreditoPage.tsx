import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, Calculator } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { downloadPdf, useCobradores } from '@/api/hooks'
import type { Cliente, ClienteListItem, Credito, Frecuencia, Liquidacion, MedioPago, Page, Plan, Simulacion } from '@/api/types'
import { Button, Field, PageHeader, Stat } from '@/components/ui'
import { fecha, money, pct } from '@/lib/format'
import { useAuth } from '@/stores/auth'

function hoyLima() {
  return new Date().toLocaleDateString('en-CA', { timeZone: 'America/Lima' })
}

function ClientePicker({ value, onChange }: { value: ClienteListItem | null; onChange: (c: ClienteListItem | null) => void }) {
  const [q, setQ] = useState('')
  const { data } = useQuery({
    queryKey: ['clientes', 'picker', q],
    queryFn: async () => (await api.get<Page<ClienteListItem>>('/clientes', { params: { q, size: 8 } })).data.items,
    enabled: q.length >= 2,
  })
  if (value)
    return (
      <div className="flex items-center justify-between rounded-md border border-stone-300 bg-stone-50 px-3 py-2 text-sm">
        <span>
          <strong>{value.nombre_completo}</strong> · DNI {value.dni ?? '—'}
        </span>
        <button type="button" className="text-xs text-brand-800 hover:underline" onClick={() => onChange(null)}>
          Cambiar
        </button>
      </div>
    )
  return (
    <div className="relative">
      <input className="input" placeholder="Buscar cliente por nombre o DNI" value={q} onChange={(e) => setQ(e.target.value)} />
      {!!data?.length && (
        <ul className="card absolute z-10 mt-1 max-h-64 w-full overflow-auto">
          {data.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                disabled={c.lista_negra}
                onClick={() => onChange(c)}
                className="w-full px-3 py-2 text-left text-sm hover:bg-stone-50 disabled:text-stone-400"
              >
                {c.nombre_completo} <span className="text-stone-500">· {c.dni ?? 'sin DNI'}</span>
                {c.lista_negra && <span className="ml-2 text-red-700">(lista negra)</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function NuevoCreditoPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const rol = useAuth((s) => s.user?.rol)
  const [cliente, setCliente] = useState<ClienteListItem | null>(null)
  const [f, setF] = useState({
    monto: '',
    frecuencia: 'DIARIO' as Frecuencia,
    n_cuotas: '26',
    fecha_desembolso: hoyLima(),
    fecha_primera_cuota: '',
    tasa_total: '',
    medio_desembolso: 'EFECTIVO' as MedioPago,
    num_operacion_desembolso: '',
    cobrador_id: '',
    observaciones: '',
  })
  const [sim, setSim] = useState<Simulacion | null>(null)
  const renovarId = params.get('renovar')
  const { data: cobradores } = useCobradores()

  // Precarga desde ?cliente_id= (y ?renovar=)
  useEffect(() => {
    const id = params.get('cliente_id')
    if (id) api.get<Cliente>(`/clientes/${id}`).then((r) => setCliente(r.data))
  }, [params])

  const { data: planes } = useQuery({
    queryKey: ['config', 'planes'],
    queryFn: async () => (await api.get<Plan[]>('/config/planes')).data,
  })
  const plazos = planes?.filter((p) => p.activo && p.frecuencia === f.frecuencia) ?? []

  const { data: liqOrigen } = useQuery({
    queryKey: ['liquidacion', renovarId, f.fecha_desembolso],
    queryFn: async () =>
      (await api.get<Liquidacion>(`/creditos/${renovarId}/liquidacion`, { params: { fecha: f.fecha_desembolso } })).data,
    enabled: !!renovarId,
  })

  const body = () => ({
    monto: f.monto,
    frecuencia: f.frecuencia,
    n_cuotas: Number(f.n_cuotas),
    fecha_desembolso: f.fecha_desembolso,
    fecha_primera_cuota: f.fecha_primera_cuota || null,
    tasa_total: f.tasa_total ? (Number(f.tasa_total) / 100).toFixed(6) : null,
  })

  const simular = useMutation({
    mutationFn: async () => (await api.post<Simulacion>('/creditos/simular', body())).data,
    onSuccess: setSim,
    onError: (e) => toast.error(errorMessage(e)),
  })

  const crear = useMutation({
    mutationFn: async () =>
      (
        await api.post<Credito>('/creditos', {
          ...body(),
          cliente_id: cliente!.id,
          cobrador_id: f.cobrador_id ? Number(f.cobrador_id) : null,
          medio_desembolso: f.medio_desembolso,
          num_operacion_desembolso: f.num_operacion_desembolso || null,
          observaciones: f.observaciones || null,
          credito_origen_id: renovarId ? Number(renovarId) : null,
        })
      ).data,
    onSuccess: async (c) => {
      toast.success(`Crédito ${c.codigo} aprobado`)
      await downloadPdf(`/creditos/${c.id}/cronograma.pdf`, `cronograma_${c.codigo}.pdf`).catch(() =>
        toast.warning('No se pudo descargar el PDF del cronograma; puede descargarlo desde el detalle.'),
      )
      navigate(`/creditos/${c.id}`)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => {
    setF({ ...f, [k]: e.target.value })
    setSim(null)
  }

  const entregar = sim && liqOrigen ? Number(sim.monto) - Number(liqOrigen.total) : null

  return (
    <>
      <PageHeader title={renovarId ? 'Renovar crédito' : 'Nuevo crédito'} subtitle="Simule, revise el cronograma y apruebe" />
      <div className="grid gap-4 xl:grid-cols-[380px_1fr]">
        <form
          className="card space-y-4 p-5"
          onSubmit={(e) => {
            e.preventDefault()
            simular.mutate()
          }}
        >
          <Field label="Cliente">
            <ClientePicker value={cliente} onChange={setCliente} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Monto (S/)">
              <input className="input tabular" type="number" step="0.01" min="1" value={f.monto} onChange={set('monto')} required />
            </Field>
            <Field label="Frecuencia">
              <select
                className="input"
                value={f.frecuencia}
                onChange={(e) => {
                  const fr = e.target.value as Frecuencia
                  const first = planes?.find((p) => p.activo && p.frecuencia === fr)
                  setF({ ...f, frecuencia: fr, n_cuotas: first ? String(first.n_cuotas) : '' })
                  setSim(null)
                }}
              >
                <option value="DIARIO">Diario</option>
                <option value="SEMANAL">Semanal</option>
                <option value="QUINCENAL">Quincenal</option>
              </select>
            </Field>
            <Field label="Plazo">
              <select className="input" value={f.n_cuotas} onChange={set('n_cuotas')}>
                {plazos.map((p) => (
                  <option key={p.id} value={p.n_cuotas}>
                    {p.n_cuotas} cuotas · {pct(p.tasa_total, 1)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Desembolso">
              <input className="input" type="date" value={f.fecha_desembolso} onChange={set('fecha_desembolso')} />
            </Field>
            <Field label="Primera cuota" hint="Vacío = automática">
              <input className="input" type="date" value={f.fecha_primera_cuota} onChange={set('fecha_primera_cuota')} />
            </Field>
            {rol === 'ADMIN' && (
              <Field label="Interés total (%)" hint="Vacío = tasa del plan">
                <input className="input" type="number" step="0.01" min="0" value={f.tasa_total} onChange={set('tasa_total')} />
              </Field>
            )}
          </div>
          <Button type="submit" variant="secondary" className="w-full" loading={simular.isPending}>
            <Calculator className="size-4" /> Simular
          </Button>

          {sim && (
            <div className="space-y-3 border-t border-stone-200 pt-4">
              <div className="grid grid-cols-2 gap-3">
                <Field label="Medio de desembolso">
                  <select className="input" value={f.medio_desembolso} onChange={(e) => setF({ ...f, medio_desembolso: e.target.value as MedioPago })}>
                    <option value="EFECTIVO">Efectivo</option>
                    <option value="TRANSFERENCIA">Transferencia</option>
                    <option value="YAPE">Yape</option>
                    <option value="PLIN">Plin</option>
                  </select>
                </Field>
                {f.medio_desembolso !== 'EFECTIVO' && (
                  <Field label="N.º operación">
                    <input
                      className="input"
                      value={f.num_operacion_desembolso}
                      onChange={(e) => setF({ ...f, num_operacion_desembolso: e.target.value })}
                      required
                    />
                  </Field>
                )}
                <Field label="Cobrador">
                  <select className="input" value={f.cobrador_id} onChange={(e) => setF({ ...f, cobrador_id: e.target.value })}>
                    <option value="">El del cliente</option>
                    {cobradores?.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.nombre}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <Field label="Observaciones">
                <input className="input" value={f.observaciones} onChange={(e) => setF({ ...f, observaciones: e.target.value })} />
              </Field>
              <Button
                type="button"
                className="w-full"
                disabled={!cliente || (entregar !== null && entregar < 0)}
                loading={crear.isPending}
                onClick={() => crear.mutate()}
              >
                Aprobar y desembolsar
              </Button>
              {!cliente && <p className="text-center text-xs text-stone-500">Seleccione un cliente para aprobar.</p>}
            </div>
          )}
        </form>

        <section className="space-y-4">
          {!sim ? (
            <div className="card flex h-full min-h-60 items-center justify-center p-8 text-sm text-stone-500">
              Complete los datos y presione «Simular» para ver la cuota, las tasas y el cronograma.
            </div>
          ) : (
            <>
              {sim.supera_tope_tea && (
                <div className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                  La TEA de este crédito ({pct(sim.tea)}) supera el tope referencial configurado ({pct(sim.tope_tea)}). Revise las
                  tasas máximas publicadas por el BCRP.
                </div>
              )}
              {liqOrigen && (
                <div className="rounded-md border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900">
                  Renovación: se cancela el saldo anterior de <strong>{money(liqOrigen.total)}</strong>
                  {Number(liqOrigen.descuento) > 0 && <> (con descuento de {money(liqOrigen.descuento)})</>}. Se entrega al cliente{' '}
                  <strong className={entregar! < 0 ? 'text-red-700' : ''}>{money(entregar)}</strong>.
                </div>
              )}
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Stat label="Cuota" value={money(sim.cuota)} tone="green" />
                <Stat label="Total a pagar" value={money(sim.total_pagar)} />
                <Stat label="Interés" value={money(sim.interes_total)} />
                <Stat label="Última cuota" value={`${fecha(sim.fecha_fin)} · ${money(sim.ultima_cuota)}`} />
                <Stat label="TEM" value={pct(sim.tem)} />
                <Stat label="TEA" value={pct(sim.tea)} tone={sim.supera_tope_tea ? 'red' : undefined} />
                <Stat label="TCEA" value={pct(sim.tcea)} />
                <Stat label="Capital + interés por cuota" value={`${money(sim.capital_cuota)} + ${money(sim.interes_cuota)}`} />
              </div>
              <div className="card max-h-[520px] overflow-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-stone-50 text-right text-xs text-stone-500 uppercase">
                    <tr>
                      <th className="px-3 py-2 font-medium">N.º</th>
                      <th className="px-3 py-2 text-left font-medium">Fecha</th>
                      <th className="px-3 py-2 font-medium">Capital</th>
                      <th className="px-3 py-2 font-medium">Interés</th>
                      <th className="px-3 py-2 font-medium">Cuota</th>
                      <th className="px-3 py-2 font-medium">Saldo</th>
                    </tr>
                  </thead>
                  <tbody className="tabular divide-y divide-stone-100 text-right">
                    {sim.cronograma.map((c) => (
                      <tr key={c.numero}>
                        <td className="px-3 py-1.5">{c.numero}</td>
                        <td className="px-3 py-1.5 text-left">{fecha(c.fecha)}</td>
                        <td className="px-3 py-1.5">{Number(c.capital).toFixed(2)}</td>
                        <td className="px-3 py-1.5">{Number(c.interes).toFixed(2)}</td>
                        <td className="px-3 py-1.5 font-medium">{Number(c.cuota).toFixed(2)}</td>
                        <td className="px-3 py-1.5">{Number(c.saldo).toFixed(2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      </div>
    </>
  )
}
