import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertTriangle, ArrowLeft, Banknote, FileText, HandHeart, RefreshCw, ScrollText, Skull } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { downloadPdf } from '@/api/hooks'
import type { Credito, KardexItem, Liquidacion, Pago } from '@/api/types'
import { AnularModal, PagosTable } from '@/features/pagos/PagosPage'
import { ReciboModal } from '@/features/pagos/ReciboModal'
import { Badge, Button, ESTADO_LABEL, ESTADO_TONE, Field, Modal, PageHeader, Spinner, Stat } from '@/components/ui'
import { fecha, fechaHora, money, pct } from '@/lib/format'
import { useAuth } from '@/stores/auth'

const ACTIVOS = ['VIGENTE', 'EN_MORA', 'VENCIDO']

export function CreditoDetailPage() {
  const id = Number(useParams().id)
  const rol = useAuth((s) => s.user?.rol)
  const qc = useQueryClient()
  const [tab, setTab] = useState<'cuotas' | 'pagos' | 'kardex'>('cuotas')
  const [verPago, setVerPago] = useState<Pago | null>(null)
  const [anularPago, setAnularPago] = useState<Pago | null>(null)
  const [condonar, setCondonar] = useState(false)
  const [condMonto, setCondMonto] = useState('')
  const [condMotivo, setCondMotivo] = useState('')
  const [castigo, setCastigo] = useState(false)
  const [motivo, setMotivo] = useState('')

  const { data: c, isLoading } = useQuery({
    queryKey: ['credito', id],
    queryFn: async () => (await api.get<Credito>(`/creditos/${id}`)).data,
  })
  const { data: kardex } = useQuery({
    queryKey: ['credito', id, 'kardex'],
    queryFn: async () => (await api.get<KardexItem[]>(`/creditos/${id}/kardex`)).data,
    enabled: tab === 'kardex',
  })
  const { data: pagos } = useQuery({
    queryKey: ['pagos', 'credito', id],
    queryFn: async () => (await api.get<Pago[]>(`/creditos/${id}/pagos`)).data,
    enabled: tab === 'pagos',
  })
  const activo = !!c && ACTIVOS.includes(c.estado)
  const { data: liq } = useQuery({
    queryKey: ['credito', id, 'liquidacion'],
    queryFn: async () => (await api.get<Liquidacion>(`/creditos/${id}/liquidacion`)).data,
    enabled: activo,
  })

  const castigar = useMutation({
    mutationFn: async () => (await api.post<Credito>(`/creditos/${id}/castigar`, { motivo })).data,
    onSuccess: (d) => {
      qc.setQueryData(['credito', id], d)
      qc.invalidateQueries({ queryKey: ['creditos'] })
      setCastigo(false)
      toast.success('Crédito castigado')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const condonarMut = useMutation({
    mutationFn: async () =>
      (await api.post<{ monto: string }>(`/creditos/${id}/condonar`, { monto: condMonto || null, motivo: condMotivo })).data,
    onSuccess: (r) => {
      toast.success(`Mora condonada: ${money(r.monto)}`)
      qc.invalidateQueries({ queryKey: ['credito', id] })
      setCondonar(false)
      setCondMonto('')
      setCondMotivo('')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const pdf = (doc: 'cronograma' | 'contrato') =>
    downloadPdf(`/creditos/${id}/${doc}.pdf`, `${doc}_${c?.codigo}.pdf`, true).catch((e) => toast.error(errorMessage(e)))

  if (isLoading || !c) return <Spinner />
  const isStaff = rol === 'ADMIN' || rol === 'CAJERO'

  return (
    <>
      <Link to="/creditos" className="mb-3 inline-flex items-center gap-1 text-sm text-stone-500 hover:text-stone-800">
        <ArrowLeft className="size-4" /> Créditos
      </Link>
      <PageHeader
        title={`Crédito ${c.codigo}`}
        subtitle={`${c.cliente.nombre_completo} · DNI ${c.cliente.dni ?? '—'}`}
        actions={
          <>
            {activo && rol !== 'ANALISTA' && (
              <Link to={`/cobrar?credito=${c.id}`}>
                <Button>
                  <Banknote className="size-4" /> Cobrar
                </Button>
              </Link>
            )}
            {rol === 'ADMIN' && activo && Number(c.mora_pendiente) > 0 && (
              <Button variant="secondary" onClick={() => setCondonar(true)}>
                <HandHeart className="size-4" /> Condonar mora
              </Button>
            )}
            <Button variant="secondary" onClick={() => pdf('cronograma')}>
              <FileText className="size-4" /> Cronograma
            </Button>
            <Button variant="secondary" onClick={() => pdf('contrato')}>
              <ScrollText className="size-4" /> Contrato
            </Button>
            {isStaff && activo && (
              <Link to={`/creditos/nuevo?cliente_id=${c.cliente.id}&renovar=${c.id}`}>
                <Button variant="secondary">
                  <RefreshCw className="size-4" /> Renovar
                </Button>
              </Link>
            )}
            {rol === 'ADMIN' && activo && (
              <Button variant="danger" onClick={() => setCastigo(true)}>
                <Skull className="size-4" /> Castigar
              </Button>
            )}
          </>
        }
      />

      {c.supera_tope_tea && (
        <div className="mb-4 flex items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
          <AlertTriangle className="size-4" /> La TEA ({pct(c.tea)}) supera el tope referencial configurado.
        </div>
      )}

      <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={ESTADO_TONE[c.estado]}>{ESTADO_LABEL[c.estado]}</Badge>
        {c.dias_atraso > 0 && <Badge tone="red">{c.dias_atraso} días de atraso</Badge>}
        {c.es_migrado && <Badge>Migrado del Excel</Badge>}
        {c.credito_origen_id && (
          <Link to={`/creditos/${c.credito_origen_id}`} className="text-brand-800 hover:underline">
            Renueva un crédito anterior ({money(c.saldo_refinanciado)} cancelados)
          </Link>
        )}
      </div>

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Monto" value={money(c.capital)} />
        <Stat label="Cuota" value={money(c.cuota)} />
        <Stat label="Avance" value={`${c.cuotas_pagadas} / ${c.n_cuotas}`} />
        <Stat label="Saldo" value={money(c.saldo)} tone="green" />
        <Stat label="Mora pendiente" value={money(c.mora_pendiente)} tone={Number(c.mora_pendiente) > 0 ? 'red' : undefined} />
        <Stat label="Para cancelar hoy" value={liq ? money(liq.total) : '—'} />
      </div>

      <div className="card mb-4 grid gap-4 p-5 text-sm sm:grid-cols-3 lg:grid-cols-6">
        <div>
          <div className="text-xs text-stone-500">Desembolso</div>
          {fecha(c.fecha_desembolso)} · {c.medio_desembolso}
        </div>
        <div>
          <div className="text-xs text-stone-500">Entregado</div>
          {money(c.monto_entregado)}
        </div>
        <div>
          <div className="text-xs text-stone-500">Última cuota</div>
          {fecha(c.fecha_fin)}
        </div>
        <div>
          <div className="text-xs text-stone-500">Interés total</div>
          {money(c.interes_total)} ({pct(c.tasa_total, 1)})
        </div>
        <div>
          <div className="text-xs text-stone-500">TEM / TEA</div>
          {pct(c.tem)} / {pct(c.tea)}
        </div>
        <div>
          <div className="text-xs text-stone-500">Cobrador</div>
          {c.cobrador?.nombre ?? '—'}
        </div>
      </div>

      <div className="mb-3 flex gap-1 border-b border-stone-200">
        {(['cuotas', 'pagos', 'kardex'] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={clsx(
              '-mb-px border-b-2 px-3 py-2 text-sm',
              tab === t ? 'border-brand-800 font-medium text-brand-900' : 'border-transparent text-stone-500',
            )}
          >
            {{ cuotas: 'Cronograma', pagos: 'Pagos', kardex: 'Kardex' }[t]}
          </button>
        ))}
      </div>

      <div className="card overflow-x-auto">
        {tab === 'pagos' ? (
          pagos?.length ? (
            <PagosTable items={pagos} onVer={setVerPago} onAnular={rol === 'ADMIN' ? setAnularPago : undefined} />
          ) : (
            <div className="px-4 py-10 text-center text-sm text-stone-500">Sin pagos registrados.</div>
          )
        ) : tab === 'cuotas' ? (
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-right text-xs text-stone-500 uppercase">
              <tr>
                <th className="px-3 py-2 font-medium">N.º</th>
                <th className="px-3 py-2 text-left font-medium">Vence</th>
                <th className="px-3 py-2 font-medium">Capital</th>
                <th className="px-3 py-2 font-medium">Interés</th>
                <th className="px-3 py-2 font-medium">Cuota</th>
                <th className="px-3 py-2 font-medium">Pagado</th>
                <th className="px-3 py-2 font-medium">Saldo</th>
                <th className="px-3 py-2 font-medium">Mora</th>
                <th className="px-3 py-2 text-left font-medium">Estado</th>
              </tr>
            </thead>
            <tbody className="tabular divide-y divide-stone-100 text-right">
              {c.cuotas.map((q) => {
                const atrasada = q.estado !== 'PAGADA' && q.dias_atraso > 0
                return (
                  <tr key={q.id} className={clsx(atrasada && 'bg-red-50/60')}>
                    <td className="px-3 py-1.5">{q.numero}</td>
                    <td className="px-3 py-1.5 text-left">{fecha(q.fecha_vencimiento)}</td>
                    <td className="px-3 py-1.5">{Number(q.capital).toFixed(2)}</td>
                    <td className="px-3 py-1.5">{Number(q.interes).toFixed(2)}</td>
                    <td className="px-3 py-1.5 font-medium">{Number(q.monto).toFixed(2)}</td>
                    <td className="px-3 py-1.5">{(Number(q.capital_pagado) + Number(q.interes_pagado)).toFixed(2)}</td>
                    <td className="px-3 py-1.5">{Number(q.saldo).toFixed(2)}</td>
                    <td className={clsx('px-3 py-1.5', Number(q.mora_pendiente) > 0 && 'text-red-700')}>
                      {Number(q.mora_pendiente) > 0 ? Number(q.mora_pendiente).toFixed(2) : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-left">
                      {q.estado === 'PAGADA' ? (
                        <Badge tone="green">Pagada {q.fecha_pago && fecha(q.fecha_pago)}</Badge>
                      ) : atrasada ? (
                        <Badge tone="red">{q.dias_atraso} d atraso</Badge>
                      ) : q.estado === 'PARCIAL' ? (
                        <Badge tone="yellow">Parcial</Badge>
                      ) : (
                        <Badge>Pendiente</Badge>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-xs text-stone-500 uppercase">
              <tr>
                <th className="px-3 py-2 text-left font-medium">Fecha</th>
                <th className="px-3 py-2 text-left font-medium">Movimiento</th>
                <th className="px-3 py-2 text-left font-medium">Detalle</th>
                <th className="px-3 py-2 text-right font-medium">Cargo</th>
                <th className="px-3 py-2 text-right font-medium">Abono</th>
                <th className="px-3 py-2 text-right font-medium">Saldo</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {kardex?.map((k) => (
                <tr key={k.id}>
                  <td className="tabular px-3 py-1.5 whitespace-nowrap">{fechaHora(k.fecha)}</td>
                  <td className="px-3 py-1.5">{k.tipo}</td>
                  <td className="px-3 py-1.5 text-stone-600">{k.glosa}</td>
                  <td className="tabular px-3 py-1.5 text-right">{Number(k.cargo) ? money(k.cargo) : ''}</td>
                  <td className="tabular px-3 py-1.5 text-right">{Number(k.abono) ? money(k.abono) : ''}</td>
                  <td className="tabular px-3 py-1.5 text-right font-medium">{money(k.saldo)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <ReciboModal pago={verPago} onClose={() => setVerPago(null)} />
      <AnularModal pago={anularPago} onClose={() => setAnularPago(null)} />
      <Modal open={condonar} onClose={() => setCondonar(false)} title="Condonar mora">
        <p className="mb-3 text-sm text-stone-600">
          Mora pendiente: <strong>{money(c.mora_pendiente)}</strong>. Se condona desde la cuota más antigua. Queda registrado con su
          motivo en el kardex y la auditoría.
        </p>
        <div className="space-y-3">
          <Field label="Monto (vacío = toda la mora)">
            <input className="input tabular" type="number" step="0.10" min="0" value={condMonto} onChange={(e) => setCondMonto(e.target.value)} />
          </Field>
          <Field label="Motivo *">
            <textarea className="input" rows={3} value={condMotivo} onChange={(e) => setCondMotivo(e.target.value)} />
          </Field>
        </div>
        <div className="mt-4 flex justify-end">
          <Button disabled={condMotivo.trim().length < 5} loading={condonarMut.isPending} onClick={() => condonarMut.mutate()}>
            Condonar
          </Button>
        </div>
      </Modal>
      <Modal open={castigo} onClose={() => setCastigo(false)} title="Castigar crédito">
        <p className="mb-3 text-sm text-stone-600">
          El saldo de {money(c.saldo)} se dará por incobrable. Esta acción queda auditada y no se puede deshacer.
        </p>
        <Field label="Motivo *">
          <textarea className="input" rows={3} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Field>
        <div className="mt-4 flex justify-end">
          <Button variant="danger" disabled={motivo.trim().length < 3} loading={castigar.isPending} onClick={() => castigar.mutate()}>
            Castigar
          </Button>
        </div>
      </Modal>
    </>
  )
}
