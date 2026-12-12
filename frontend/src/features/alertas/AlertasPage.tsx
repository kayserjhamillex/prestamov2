import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { CheckCircle2, MessageCircle, Send } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { useZonas } from '@/api/hooks'
import { Badge, Button, Empty, Field, PageHeader, Spinner } from '@/components/ui'
import { money } from '@/lib/format'
import { useAuth } from '@/stores/auth'

type TipoAlerta = 'VENCE_HOY' | 'ATRASO' | 'RENOVACION'
interface Alerta {
  tipo: TipoAlerta
  credito_id: number
  codigo: string | null
  cliente_id: number
  cliente: string
  celular: string | null
  zona: string
  cobrador: string
  monto: string
  dias_atraso: number
  cuotas_pendientes: number
  mensaje: string
  whatsapp_url: string | null
  recordado_hoy: boolean
}
interface Respuesta {
  webhook: boolean
  alertas: Record<TipoAlerta, Alerta[]>
}

const TABS: { tipo: TipoAlerta; label: string; ayuda: string }[] = [
  { tipo: 'VENCE_HOY', label: 'Vencen hoy', ayuda: 'Clientes al día con cuota que vence hoy.' },
  { tipo: 'ATRASO', label: 'Atrasados', ayuda: 'Créditos con más días de atraso que el límite configurado.' },
  { tipo: 'RENOVACION', label: 'Por terminar', ayuda: 'Créditos al día con pocas cuotas pendientes: candidatos a renovación.' },
]

export function AlertasPage() {
  const qc = useQueryClient()
  const rol = useAuth((s) => s.user?.rol)
  const [params, setParams] = useSearchParams()
  const tipo = (params.get('tipo') as TipoAlerta) || 'VENCE_HOY'
  const [zona, setZona] = useState('')
  const [sel, setSel] = useState<Set<number>>(new Set())
  const { data: zonas } = useZonas()
  const { data, isLoading } = useQuery({
    queryKey: ['alertas', zona],
    queryFn: async () => (await api.get<Respuesta>('/alertas', { params: zona ? { zona_id: zona } : {} })).data,
  })
  const items = data?.alertas[tipo] ?? []
  const filtro = zona ? { zona_id: zona } : {}

  const registrar = useMutation({
    mutationFn: async (ids: number[]) => api.post('/alertas/registrar', { tipo, credito_ids: ids }, { params: filtro }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['alertas'] }),
  })
  const enviar = useMutation({
    mutationFn: async () =>
      (await api.post<{ enviados: number }>('/alertas/enviar', { tipo, credito_ids: [...sel] }, { params: filtro })).data,
    onSuccess: (r) => {
      toast.success(`Se enviaron ${r.enviados} recordatorio(s) al webhook`)
      setSel(new Set())
      qc.invalidateQueries({ queryKey: ['alertas'] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const abrirWhatsapp = (a: Alerta) => {
    if (!a.whatsapp_url) return
    window.open(a.whatsapp_url, '_blank', 'noopener')
    registrar.mutate([a.credito_id])
  }
  const toggle = (id: number) => {
    const s = new Set(sel)
    if (s.has(id)) s.delete(id)
    else s.add(id)
    setSel(s)
  }
  const pendientes = items.filter((a) => !a.recordado_hoy && a.whatsapp_url)
  const puedeEnviar = rol === 'ADMIN' || rol === 'CAJERO'

  return (
    <>
      <PageHeader title="Alertas" subtitle="Recordatorios de pago y candidatos a renovación" />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="flex rounded-md border border-stone-300 bg-white p-0.5 text-sm">
          {TABS.map((t) => (
            <button
              key={t.tipo}
              onClick={() => {
                setParams({ tipo: t.tipo })
                setSel(new Set())
              }}
              className={clsx('rounded px-3 py-1.5', tipo === t.tipo ? 'bg-brand-800 text-white' : 'text-stone-600 hover:bg-stone-50')}
            >
              {t.label} <span className="tabular opacity-75">{data?.alertas[t.tipo].length ?? ''}</span>
            </button>
          ))}
        </div>
        <Field label="Zona">
          <select className="input" value={zona} onChange={(e) => setZona(e.target.value)}>
            <option value="">Todas</option>
            {zonas?.map((z) => (
              <option key={z.id} value={z.id}>
                {z.nombre}
              </option>
            ))}
          </select>
        </Field>
        {puedeEnviar && (
          <div className="ml-auto flex items-center gap-2">
            {data && !data.webhook && (
              <span className="text-xs text-stone-500">
                Envío automático desactivado: configure <code>whatsapp_webhook_url</code> en Configuración.
              </span>
            )}
            <Button disabled={!data?.webhook || !sel.size} loading={enviar.isPending} onClick={() => enviar.mutate()}>
              <Send className="size-4" /> Enviar {sel.size || ''} por webhook
            </Button>
          </div>
        )}
      </div>
      <p className="mb-3 text-sm text-stone-500">{TABS.find((t) => t.tipo === tipo)?.ayuda}</p>
      <div className="card">
        {isLoading ? (
          <Spinner />
        ) : !items.length ? (
          <Empty>No hay alertas de este tipo.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
                <tr>
                  {puedeEnviar && data?.webhook && (
                    <th className="w-8 px-3 py-2">
                      <input
                        type="checkbox"
                        aria-label="Seleccionar pendientes"
                        checked={sel.size > 0 && sel.size === pendientes.length}
                        onChange={(e) => setSel(e.target.checked ? new Set(pendientes.map((a) => a.credito_id)) : new Set())}
                      />
                    </th>
                  )}
                  <th className="px-3 py-2 font-medium">Cliente</th>
                  <th className="px-3 py-2 font-medium">Zona / cobrador</th>
                  <th className="px-3 py-2 text-right font-medium">{tipo === 'RENOVACION' ? 'Saldo' : 'Monto'}</th>
                  <th className="px-3 py-2 font-medium">{tipo === 'RENOVACION' ? 'Cuotas' : 'Atraso'}</th>
                  <th className="px-3 py-2 font-medium">Mensaje</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {items.map((a) => (
                  <tr key={a.credito_id} className={clsx(a.recordado_hoy && 'text-stone-500')}>
                    {puedeEnviar && data?.webhook && (
                      <td className="px-3 py-2">
                        <input type="checkbox" checked={sel.has(a.credito_id)} disabled={!a.whatsapp_url} onChange={() => toggle(a.credito_id)} aria-label={`Seleccionar ${a.cliente}`} />
                      </td>
                    )}
                    <td className="px-3 py-2">
                      <Link to={`/creditos/${a.credito_id}`} className="font-medium hover:underline">
                        {a.cliente}
                      </Link>
                      <div className="text-xs text-stone-500">
                        {a.codigo} · {a.celular ?? 'sin celular'}
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      {a.zona}
                      <div className="text-xs text-stone-500">{a.cobrador}</div>
                    </td>
                    <td className="tabular px-3 py-2 text-right font-medium">{money(a.monto)}</td>
                    <td className="px-3 py-2">
                      {tipo === 'RENOVACION' ? (
                        `${a.cuotas_pendientes} pendiente(s)`
                      ) : a.dias_atraso ? (
                        <Badge tone="red">{a.dias_atraso} días</Badge>
                      ) : (
                        <Badge tone="blue">Hoy</Badge>
                      )}
                    </td>
                    <td className="max-w-md px-3 py-2 text-xs text-stone-600">{a.mensaje}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap">
                      {a.recordado_hoy && (
                        <span className="mr-2 inline-flex items-center gap-1 text-xs text-green-700">
                          <CheckCircle2 className="size-3.5" /> Recordado hoy
                        </span>
                      )}
                      <Button size="sm" variant="secondary" disabled={!a.whatsapp_url} onClick={() => abrirWhatsapp(a)}>
                        <MessageCircle className="size-3.5" /> WhatsApp
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  )
}
