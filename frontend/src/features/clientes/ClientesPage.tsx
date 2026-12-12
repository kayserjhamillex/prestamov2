import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Plus, Search } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import { useZonas } from '@/api/hooks'
import type { Calificacion, ClienteListItem, Page } from '@/api/types'
import { Badge, Button, CALIF_TONE, Empty, Modal, PageHeader, Pagination, Spinner } from '@/components/ui'
import { useAuth } from '@/stores/auth'
import { ClienteForm } from './ClienteForm'

export function ClientesPage() {
  const rol = useAuth((s) => s.user?.rol)
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [zona, setZona] = useState('')
  const [calif, setCalif] = useState<Calificacion | ''>('')
  const [page, setPage] = useState(1)
  const [nuevo, setNuevo] = useState(false)
  const search = useDeferredValue(q)
  const { data: zonas } = useZonas()

  const { data, isLoading } = useQuery({
    queryKey: ['clientes', { search, zona, calif, page }],
    queryFn: async () =>
      (
        await api.get<Page<ClienteListItem>>('/clientes', {
          params: { q: search || undefined, zona_id: zona || undefined, calificacion: calif || undefined, page },
        })
      ).data,
    placeholderData: keepPreviousData,
  })

  return (
    <>
      <PageHeader
        title="Clientes"
        subtitle="Directorio, calificación y zona de cobro"
        actions={
          rol !== 'ANALISTA' && (
            <Button onClick={() => setNuevo(true)}>
              <Plus className="size-4" /> Nuevo cliente
            </Button>
          )
        }
      />
      <div className="card">
        <div className="flex flex-wrap gap-3 border-b border-stone-200 p-4">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
            <input
              className="input pl-9"
              placeholder="Buscar por nombre o DNI"
              value={q}
              onChange={(e) => {
                setQ(e.target.value)
                setPage(1)
              }}
            />
          </div>
          <select className="input w-auto" value={zona} onChange={(e) => (setZona(e.target.value), setPage(1))}>
            <option value="">Todas las zonas</option>
            {zonas?.map((z) => (
              <option key={z.id} value={z.id}>
                {z.nombre}
              </option>
            ))}
          </select>
          <select
            className="input w-auto"
            value={calif}
            onChange={(e) => (setCalif(e.target.value as Calificacion | ''), setPage(1))}
          >
            <option value="">Toda calificación</option>
            {Object.keys(CALIF_TONE).map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        {isLoading ? (
          <Spinner />
        ) : !data?.items.length ? (
          <Empty>No se encontraron clientes.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Cliente</th>
                  <th className="px-4 py-2.5 font-medium">DNI</th>
                  <th className="px-4 py-2.5 font-medium">Celular</th>
                  <th className="px-4 py-2.5 font-medium">Zona</th>
                  <th className="px-4 py-2.5 font-medium">Cobrador</th>
                  <th className="px-4 py-2.5 font-medium">Calificación</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {data.items.map((c) => (
                  <tr
                    key={c.id}
                    className="cursor-pointer hover:bg-stone-50"
                    onClick={() => navigate(`/clientes/${c.id}`)}
                  >
                    <td className="px-4 py-2.5">
                      <Link to={`/clientes/${c.id}`} className="font-medium hover:underline">
                        {c.nombre_completo}
                      </Link>
                      {c.lista_negra && (
                        <span className="ml-2">
                          <Badge tone="red">Lista negra</Badge>
                        </span>
                      )}
                      {c.negocio && <div className="text-xs text-stone-500">{c.negocio}</div>}
                    </td>
                    <td className="tabular px-4 py-2.5">{c.dni ?? '—'}</td>
                    <td className="tabular px-4 py-2.5">{c.celular ?? '—'}</td>
                    <td className="px-4 py-2.5">{c.zona?.nombre ?? '—'}</td>
                    <td className="px-4 py-2.5">{c.cobrador?.nombre ?? '—'}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={CALIF_TONE[c.calificacion]}>{c.calificacion}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={data.page} size={data.size} total={data.total} onPage={setPage} />}
      </div>

      <Modal open={nuevo} onClose={() => setNuevo(false)} title="Nuevo cliente" wide>
        <ClienteForm onDone={(c) => navigate(`/clientes/${c.id}`)} />
      </Modal>
    </>
  )
}
