import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { useCobradores } from '@/api/hooks'
import type { Page, Pago } from '@/api/types'
import { Badge, Button, Empty, Field, Modal, PageHeader, Pagination, Spinner } from '@/components/ui'
import { fechaHora, money } from '@/lib/format'
import { useAuth } from '@/stores/auth'
import { ReciboModal } from './ReciboModal'

const hoy = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/Lima' })

export function PagosTable({ items, onVer, onAnular }: { items: Pago[]; onVer: (p: Pago) => void; onAnular?: (p: Pago) => void }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
          <tr>
            <th className="px-4 py-2.5 font-medium">Comprobante</th>
            <th className="px-4 py-2.5 font-medium">Fecha</th>
            <th className="px-4 py-2.5 font-medium">Cliente</th>
            <th className="px-4 py-2.5 font-medium">Medio</th>
            <th className="px-4 py-2.5 text-right font-medium">Monto</th>
            <th className="px-4 py-2.5 text-right font-medium">Mora</th>
            <th className="px-4 py-2.5 text-right font-medium">Saldo nuevo</th>
            <th className="px-4 py-2.5 font-medium">Cobrador</th>
            <th className="px-4 py-2.5" />
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-100">
          {items.map((p) => (
            <tr key={p.id} className={clsx(p.anulado && 'text-stone-400 line-through decoration-stone-300')}>
              <td className="px-4 py-2.5 font-mono text-xs no-underline">
                <button className="hover:underline" onClick={() => onVer(p)}>
                  {p.comprobante}
                </button>
                {p.anulado && (
                  <span className="ml-1 inline-block no-underline">
                    <Badge tone="red">Anulado</Badge>
                  </span>
                )}
              </td>
              <td className="tabular px-4 py-2.5 whitespace-nowrap">{fechaHora(p.fecha_hora)}</td>
              <td className="px-4 py-2.5">
                <Link to={`/creditos/${p.credito.id}`} className="hover:underline">
                  {p.cliente_nombre}
                </Link>
                <div className="text-xs text-stone-500">{p.credito.codigo}</div>
              </td>
              <td className="px-4 py-2.5">
                {p.medio}
                {p.num_operacion && <div className="text-xs text-stone-500">Op. {p.num_operacion}</div>}
              </td>
              <td className="tabular px-4 py-2.5 text-right font-medium">{money(p.monto)}</td>
              <td className="tabular px-4 py-2.5 text-right">{Number(p.aplicado_mora) ? money(p.aplicado_mora) : '—'}</td>
              <td className="tabular px-4 py-2.5 text-right">{money(p.saldo_nuevo)}</td>
              <td className="px-4 py-2.5">{p.cobrador.nombre}</td>
              <td className="px-4 py-2.5 text-right whitespace-nowrap">
                <Button variant="ghost" size="sm" onClick={() => onVer(p)}>
                  Ver
                </Button>
                {onAnular && !p.anulado && (
                  <Button variant="ghost" size="sm" className="text-red-700" onClick={() => onAnular(p)}>
                    Anular
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function AnularModal({ pago, onClose }: { pago: Pago | null; onClose: () => void }) {
  const qc = useQueryClient()
  const [motivo, setMotivo] = useState('')
  const anular = useMutation({
    mutationFn: async () => (await api.post<Pago>(`/pagos/${pago!.id}/anular`, { motivo })).data,
    onSuccess: (p) => {
      toast.success(`Pago ${p.comprobante} anulado`)
      qc.invalidateQueries({ queryKey: ['pagos'] })
      qc.invalidateQueries({ queryKey: ['credito'] })
      qc.invalidateQueries({ queryKey: ['creditos'] })
      setMotivo('')
      onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Modal open={!!pago} onClose={onClose} title={`Anular pago ${pago?.comprobante ?? ''}`}>
      <p className="mb-3 text-sm text-stone-600">
        Se revertirán {money(pago?.monto)} en el crédito {pago?.credito.codigo}. El pago no se borra: queda marcado como anulado y
        auditado. Solo se puede anular el último pago vigente de cada crédito.
      </p>
      <Field label="Motivo *">
        <textarea className="input" rows={3} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
      </Field>
      <div className="mt-4 flex justify-end">
        <Button variant="danger" disabled={motivo.trim().length < 5} loading={anular.isPending} onClick={() => anular.mutate()}>
          Anular pago
        </Button>
      </div>
    </Modal>
  )
}

export function PagosPage() {
  const rol = useAuth((s) => s.user?.rol)
  const [f, setF] = useState({ desde: hoy(), hasta: hoy(), medio: '', cobrador_id: '', anulado: '', q: '' })
  const [page, setPage] = useState(1)
  const [ver, setVer] = useState<Pago | null>(null)
  const [anular, setAnular] = useState<Pago | null>(null)
  const { data: cobradores } = useCobradores(rol !== 'COBRADOR')

  const { data, isLoading } = useQuery({
    queryKey: ['pagos', f, page],
    queryFn: async () =>
      (
        await api.get<Page<Pago>>('/pagos', {
          params: Object.fromEntries(Object.entries({ ...f, page }).filter(([, v]) => v !== '')),
        })
      ).data,
    placeholderData: keepPreviousData,
  })
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => {
    setF({ ...f, [k]: e.target.value })
    setPage(1)
  }
  const totalPagina = data?.items.filter((p) => !p.anulado).reduce((s, p) => s + Number(p.monto), 0) ?? 0

  return (
    <>
      <PageHeader
        title="Pagos"
        subtitle="Comprobantes emitidos, reimpresión y anulaciones"
        actions={
          rol !== 'ANALISTA' && (
            <Link to="/cobrar">
              <Button>
                <Plus className="size-4" /> Cobrar
              </Button>
            </Link>
          )
        }
      />
      <div className="card">
        <div className="flex flex-wrap items-end gap-3 border-b border-stone-200 p-4">
          <Field label="Desde">
            <input type="date" className="input" value={f.desde} onChange={set('desde')} />
          </Field>
          <Field label="Hasta">
            <input type="date" className="input" value={f.hasta} onChange={set('hasta')} />
          </Field>
          <Field label="Medio">
            <select className="input" value={f.medio} onChange={set('medio')}>
              <option value="">Todos</option>
              <option>EFECTIVO</option>
              <option>YAPE</option>
              <option>PLIN</option>
              <option>TRANSFERENCIA</option>
            </select>
          </Field>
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
          <Field label="Estado">
            <select className="input" value={f.anulado} onChange={set('anulado')}>
              <option value="">Todos</option>
              <option value="false">Vigentes</option>
              <option value="true">Anulados</option>
            </select>
          </Field>
          <Field label="Buscar">
            <input className="input" placeholder="Cliente, DNI, crédito" value={f.q} onChange={set('q')} />
          </Field>
          <div className="ml-auto text-right">
            <div className="text-xs text-stone-500">Total vigente (página)</div>
            <div className="tabular text-lg font-semibold">{money(totalPagina)}</div>
          </div>
        </div>
        {isLoading ? (
          <Spinner />
        ) : !data?.items.length ? (
          <Empty>No hay pagos en el periodo.</Empty>
        ) : (
          <PagosTable items={data.items} onVer={setVer} onAnular={rol === 'ADMIN' ? setAnular : undefined} />
        )}
        {data && <Pagination page={data.page} size={data.size} total={data.total} onPage={setPage} />}
      </div>
      <ReciboModal pago={ver} onClose={() => setVer(null)} />
      <AnularModal pago={anular} onClose={() => setAnular(null)} />
    </>
  )
}
