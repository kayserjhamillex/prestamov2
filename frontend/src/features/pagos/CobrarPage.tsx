import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Search } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import type { Credito, CreditoListItem, MedioPago, Page, Pago, PagoPreview } from '@/api/types'
import { Badge, Button, Empty, ESTADO_LABEL, ESTADO_TONE, Field, PageHeader, Spinner, Stat } from '@/components/ui'
import { fecha, money } from '@/lib/format'
import { EvidenciaPago, leerEvidencia } from './EvidenciaPago'
import { ReciboModal } from './ReciboModal'

const newKey = () => crypto.randomUUID().replace(/-/g, '')

function BuscarCredito({ onPick }: { onPick: (id: number) => void }) {
  const [q, setQ] = useState('')
  const { data, isFetching } = useQuery({
    queryKey: ['creditos', 'cobro', q],
    queryFn: async () =>
      (await api.get<Page<CreditoListItem>>('/creditos', { params: { q, activos: true, size: 10, orden: 'cliente' } })).data
        .items,
    enabled: q.trim().length >= 2,
  })
  return (
    <div className="card p-4">
      <div className="relative">
        <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
        <input
          autoFocus
          className="input pl-9"
          placeholder="Nombre, DNI o código del crédito"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {isFetching && <Spinner />}
      {data && !data.length && <Empty>No hay créditos activos que coincidan.</Empty>}
      <ul className="mt-2 divide-y divide-stone-100">
        {data?.map((c) => (
          <li key={c.id}>
            <button onClick={() => onPick(c.id)} className="flex w-full items-center justify-between gap-3 px-2 py-2.5 text-left hover:bg-stone-50">
              <div>
                <div className="font-medium">{c.cliente.nombre_completo}</div>
                <div className="text-xs text-stone-500">
                  {c.codigo} · cuota {money(c.cuota)} · {c.cuotas_pagadas}/{c.n_cuotas}
                </div>
              </div>
              <div className="text-right">
                <Badge tone={ESTADO_TONE[c.estado]}>{ESTADO_LABEL[c.estado]}</Badge>
                <div className="tabular text-sm font-medium">{money(c.saldo)}</div>
              </div>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function CobrarPage() {
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const creditoId = params.get('credito') ? Number(params.get('credito')) : null
  const [monto, setMonto] = useState('')
  const [total, setTotal] = useState(false)
  const [medio, setMedio] = useState<MedioPago>('EFECTIVO')
  const [operacion, setOperacion] = useState('')
  const [key, setKey] = useState(newKey)
  const [evidencia, setEvidencia] = useState<File | null>(null)
  const [recibo, setRecibo] = useState<Pago | null>(null)

  const { data: c, isLoading } = useQuery({
    queryKey: ['credito', creditoId],
    queryFn: async () => (await api.get<Credito>(`/creditos/${creditoId}`)).data,
    enabled: !!creditoId,
  })

  useEffect(() => {
    setMonto('')
    setTotal(false)
    setEvidencia(null)
    setKey(newKey())
  }, [creditoId])

  const pendientes = useMemo(() => c?.cuotas.filter((q) => q.estado !== 'PAGADA') ?? [], [c])
  const vencidas = pendientes.filter((q) => q.dias_atraso > 0)
  const atrasado = vencidas.reduce((s, q) => s + Number(q.saldo) + Number(q.mora_pendiente), 0)
  const proxima = pendientes[0]

  const previewBody = { credito_id: creditoId, monto: total ? null : monto || null, cancelacion_total: total }
  const valido = total || Number(monto) > 0
  const { data: preview, error: previewError } = useQuery({
    queryKey: ['pago-preview', previewBody],
    queryFn: async () => (await api.post<PagoPreview>('/pagos/previsualizar', previewBody)).data,
    enabled: !!c && valido,
    retry: false,
  })

  const pagar = useMutation({
    mutationFn: async () =>
      (
        await api.post<Pago>('/pagos', {
          ...previewBody,
          medio,
          num_operacion: operacion || null,
          idempotency_key: key,
          evidencia_base64: await leerEvidencia(evidencia),
        })
      ).data,
    onSuccess: (p) => {
      setRecibo(p)
      setKey(newKey())
      setMonto('')
      setTotal(false)
      setOperacion('')
      setEvidencia(null)
      qc.invalidateQueries({ queryKey: ['credito', creditoId] })
      qc.invalidateQueries({ queryKey: ['creditos'] })
      qc.invalidateQueries({ queryKey: ['pagos'] })
      toast.success(`Pago registrado: ${p.comprobante}`)
    },
    onError: (e) => toast.error(e instanceof Error && e.name === 'Error' ? e.message : errorMessage(e)),
  })

  const rapido = (v: number) => {
    setTotal(false)
    setMonto(v.toFixed(2))
  }

  return (
    <>
      <PageHeader title="Cobrar" subtitle="Busque el cliente, ingrese el monto y el sistema distribuye el pago" />
      {!creditoId ? (
        <BuscarCredito onPick={(id) => setParams({ credito: String(id) })} />
      ) : isLoading || !c ? (
        <Spinner />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1fr_400px]">
          <section className="space-y-4">
            <div className="card flex flex-wrap items-center justify-between gap-3 p-4">
              <div>
                <div className="text-lg font-semibold">{c.cliente.nombre_completo}</div>
                <div className="text-sm text-stone-500">
                  {c.codigo} · DNI {c.cliente.dni ?? '—'} · {c.cliente.direccion ?? 'sin dirección'}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={ESTADO_TONE[c.estado]}>{ESTADO_LABEL[c.estado]}</Badge>
                <Button variant="ghost" size="sm" disabled={pagar.isPending} onClick={() => setParams({})}>
                  Cambiar
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Cuota" value={money(c.cuota)} />
              <Stat label="Saldo" value={money(c.saldo)} />
              <Stat label="Mora pendiente" value={money(c.mora_pendiente)} tone={Number(c.mora_pendiente) > 0 ? 'red' : undefined} />
              <Stat label="Atrasado (con mora)" value={money(atrasado)} tone={atrasado > 0 ? 'red' : undefined} />
            </div>
            <div className="card max-h-96 overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-stone-50 text-right text-xs text-stone-500 uppercase">
                  <tr>
                    <th className="px-3 py-2 font-medium">N.º</th>
                    <th className="px-3 py-2 text-left font-medium">Vence</th>
                    <th className="px-3 py-2 font-medium">Saldo cuota</th>
                    <th className="px-3 py-2 font-medium">Mora</th>
                    <th className="px-3 py-2 text-left font-medium">Atraso</th>
                  </tr>
                </thead>
                <tbody className="tabular divide-y divide-stone-100 text-right">
                  {pendientes.map((q) => {
                    const d = preview?.detalle.find((x) => x.numero === q.numero)
                    return (
                      <tr key={q.id} className={clsx(d && (d.completo_cuota ? 'bg-green-50' : 'bg-amber-50'))}>
                        <td className="px-3 py-1.5">{q.numero}</td>
                        <td className="px-3 py-1.5 text-left">{fecha(q.fecha_vencimiento)}</td>
                        <td className="px-3 py-1.5">{money(q.saldo)}</td>
                        <td className={clsx('px-3 py-1.5', Number(q.mora_pendiente) > 0 && 'text-red-700')}>
                          {Number(q.mora_pendiente) > 0 ? money(q.mora_pendiente) : '—'}
                        </td>
                        <td className="px-3 py-1.5 text-left">
                          {q.dias_atraso > 0 ? <span className="text-red-700">{q.dias_atraso} días</span> : <span className="text-stone-400">al día</span>}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="card h-fit space-y-4 p-5">
            <div className="flex flex-wrap gap-2">
              {proxima && (
                <Button variant="secondary" size="sm" onClick={() => rapido(Number(proxima.saldo) + Number(proxima.mora_pendiente))}>
                  1 cuota
                </Button>
              )}
              {atrasado > 0 && (
                <Button variant="secondary" size="sm" onClick={() => rapido(atrasado)}>
                  Todo lo atrasado
                </Button>
              )}
              <Button
                variant={total ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => {
                  setTotal(true)
                  setMonto('')
                }}
              >
                Cancelar crédito
              </Button>
            </div>
            <Field label="Monto recibido (S/)">
              <input
                className="input tabular text-2xl font-semibold"
                type="number"
                step="0.10"
                min="0"
                inputMode="decimal"
                value={total ? (preview?.monto ?? '') : monto}
                disabled={total}
                onChange={(e) => {
                  setTotal(false)
                  setMonto(e.target.value)
                }}
              />
            </Field>
            <div className="grid grid-cols-4 gap-1.5">
              {(['EFECTIVO', 'YAPE', 'PLIN', 'TRANSFERENCIA'] as MedioPago[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMedio(m)}
                  className={clsx(
                    'rounded-md border px-1 py-2 text-xs font-medium',
                    medio === m ? 'border-brand-800 bg-brand-50 text-brand-900' : 'border-stone-300 text-stone-600',
                  )}
                >
                  {m === 'TRANSFERENCIA' ? 'Transf.' : m.charAt(0) + m.slice(1).toLowerCase()}
                </button>
              ))}
            </div>
            {medio !== 'EFECTIVO' && (
              <Field label={medio === 'TRANSFERENCIA' ? 'N.º de operación *' : 'N.º de operación'}>
                <input className="input" value={operacion} onChange={(e) => setOperacion(e.target.value)} />
              </Field>
            )}

            <EvidenciaPago key={creditoId} file={evidencia} onChange={setEvidencia} disabled={pagar.isPending} />

            {valido && previewError && <p className="rounded bg-red-50 px-3 py-2 text-sm text-red-800">{errorMessage(previewError)}</p>}
            {valido && preview && (
              <div className="rounded-md bg-stone-50 p-3 text-sm">
                <div className="mb-2 text-xs font-medium text-stone-500 uppercase">Distribución</div>
                <dl className="tabular grid grid-cols-2 gap-y-1">
                  <dt>Mora</dt>
                  <dd className="text-right">{money(preview.mora)}</dd>
                  <dt>Interés</dt>
                  <dd className="text-right">{money(preview.interes)}</dd>
                  <dt>Capital</dt>
                  <dd className="text-right">{money(preview.capital)}</dd>
                  {Number(preview.descuento) > 0 && (
                    <>
                      <dt className="text-brand-800">Descuento interés</dt>
                      <dd className="text-right text-brand-800">−{money(preview.descuento)}</dd>
                    </>
                  )}
                  <dt className="border-t border-stone-200 pt-1">Saldo nuevo</dt>
                  <dd className="border-t border-stone-200 pt-1 text-right font-semibold">{money(preview.saldo_nuevo)}</dd>
                </dl>
                <div className="mt-2 text-xs text-stone-500">
                  Cubre cuota(s): {preview.detalle.map((d) => `${d.numero}${d.completo_cuota ? '' : ' (parcial)'}`).join(', ')} ·
                  quedan {preview.cuotas_restantes}
                </div>
              </div>
            )}
            <Button
              className="w-full py-3 text-base"
              disabled={!preview || !!previewError || (medio === 'TRANSFERENCIA' && !operacion.trim())}
              loading={pagar.isPending}
              onClick={() => pagar.mutate()}
            >
              Registrar pago {preview && money(preview.monto)}
            </Button>
          </section>
        </div>
      )}
      <ReciboModal pago={recibo} onClose={() => setRecibo(null)} />
    </>
  )
}
