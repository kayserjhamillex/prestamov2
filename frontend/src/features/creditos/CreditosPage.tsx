import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Plus, Search } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import { useZonas } from '@/api/hooks'
import type { CreditoListItem, EstadoCredito, Page } from '@/api/types'
import { Badge, Button, Empty, ESTADO_LABEL, ESTADO_TONE, PageHeader, Pagination, Spinner } from '@/components/ui'
import { fecha, money } from '@/lib/format'
import { useAuth } from '@/stores/auth'

export function CreditosTable({ items, showCliente = true }: { items: CreditoListItem[]; showCliente?: boolean }) {
  const navigate = useNavigate()
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
          <tr>
            <th className="px-4 py-2.5 font-medium">Código</th>
            {showCliente && <th className="px-4 py-2.5 font-medium">Cliente</th>}
            <th className="px-4 py-2.5 font-medium">Desembolso</th>
            <th className="px-4 py-2.5 text-right font-medium">Monto</th>
            <th className="px-4 py-2.5 text-right font-medium">Cuota</th>
            <th className="px-4 py-2.5 text-right font-medium">Avance</th>
            <th className="px-4 py-2.5 text-right font-medium">Saldo</th>
            <th className="px-4 py-2.5 font-medium">Estado</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-100">
          {items.map((c) => (
            <tr key={c.id} className="cursor-pointer hover:bg-stone-50" onClick={() => navigate(`/creditos/${c.id}`)}>
              <td className="px-4 py-2.5 font-mono text-xs">
                <Link to={`/creditos/${c.id}`} className="hover:underline">
                  {c.codigo}
                </Link>
                {c.es_migrado && <div className="text-[10px] text-stone-400">migrado</div>}
              </td>
              {showCliente && (
                <td className="px-4 py-2.5">
                  <div className="font-medium">{c.cliente.nombre_completo}</div>
                  <div className="text-xs text-stone-500">{c.cobrador?.nombre ?? 'Sin cobrador'}</div>
                </td>
              )}
              <td className="tabular px-4 py-2.5">{fecha(c.fecha_desembolso)}</td>
              <td className="tabular px-4 py-2.5 text-right">{money(c.capital)}</td>
              <td className="tabular px-4 py-2.5 text-right">{money(c.cuota)}</td>
              <td className="tabular px-4 py-2.5 text-right">
                {c.cuotas_pagadas}/{c.n_cuotas}
              </td>
              <td className="tabular px-4 py-2.5 text-right font-medium">{money(c.saldo)}</td>
              <td className="px-4 py-2.5">
                <Badge tone={ESTADO_TONE[c.estado]}>{ESTADO_LABEL[c.estado]}</Badge>
                {c.dias_atraso > 0 && <span className="ml-1 text-xs text-red-700">{c.dias_atraso} d</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function CreditosPage() {
  const rol = useAuth((s) => s.user?.rol)
  const [q, setQ] = useState('')
  const [estado, setEstado] = useState<EstadoCredito | 'ACTIVOS' | ''>('ACTIVOS')
  const [zona, setZona] = useState('')
  const [orden, setOrden] = useState('reciente')
  const [page, setPage] = useState(1)
  const search = useDeferredValue(q)
  const { data: zonas } = useZonas()

  const { data, isLoading } = useQuery({
    queryKey: ['creditos', { search, estado, zona, orden, page }],
    queryFn: async () =>
      (
        await api.get<Page<CreditoListItem>>('/creditos', {
          params: {
            q: search || undefined,
            estado: estado && estado !== 'ACTIVOS' ? estado : undefined,
            activos: estado === 'ACTIVOS' || undefined,
            zona_id: zona || undefined,
            orden,
            page,
          },
        })
      ).data,
    placeholderData: keepPreviousData,
  })

  return (
    <>
      <PageHeader
        title="Créditos"
        subtitle="Cartera, estados y atrasos"
        actions={
          (rol === 'ADMIN' || rol === 'CAJERO') && (
            <Link to="/creditos/nuevo">
              <Button>
                <Plus className="size-4" /> Nuevo crédito
              </Button>
            </Link>
          )
        }
      />
      <div className="card">
        <div className="flex flex-wrap gap-3 border-b border-stone-200 p-4">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
            <input
              className="input pl-9"
              placeholder="Código, cliente o DNI"
              value={q}
              onChange={(e) => (setQ(e.target.value), setPage(1))}
            />
          </div>
          <select className="input w-auto" value={estado} onChange={(e) => (setEstado(e.target.value as EstadoCredito), setPage(1))}>
            <option value="ACTIVOS">Activos</option>
            <option value="">Todos</option>
            {Object.entries(ESTADO_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select className="input w-auto" value={zona} onChange={(e) => (setZona(e.target.value), setPage(1))}>
            <option value="">Todas las zonas</option>
            {zonas?.map((z) => (
              <option key={z.id} value={z.id}>
                {z.nombre}
              </option>
            ))}
          </select>
          <select className="input w-auto" value={orden} onChange={(e) => setOrden(e.target.value)}>
            <option value="reciente">Más recientes</option>
            <option value="atraso">Mayor atraso</option>
            <option value="cliente">Por cliente</option>
          </select>
        </div>
        {isLoading ? <Spinner /> : !data?.items.length ? <Empty>No hay créditos.</Empty> : <CreditosTable items={data.items} />}
        {data && <Pagination page={data.page} size={data.size} total={data.total} onPage={setPage} />}
      </div>
    </>
  )
}
