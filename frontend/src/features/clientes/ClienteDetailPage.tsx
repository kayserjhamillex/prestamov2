import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Ban, Camera, FileSpreadsheet, FileText, MapPin, MessageCircle, Pencil } from 'lucide-react'
import { descargar } from '@/features/reportes/ReportesPage'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { fetchBlobUrl } from '@/api/hooks'
import type { Cliente, CreditoListItem } from '@/api/types'
import { Badge, Button, CALIF_TONE, Empty, Field, Modal, PageHeader, Spinner } from '@/components/ui'
import { CreditosTable } from '@/features/creditos/CreditosPage'
import { fecha } from '@/lib/format'
import { useAuth } from '@/stores/auth'
import { ClienteForm } from './ClienteForm'

function Foto({ cliente, tipo, canUpload }: { cliente: Cliente; tipo: 'dni' | 'negocio'; canUpload: boolean }) {
  const qc = useQueryClient()
  const input = useRef<HTMLInputElement>(null)
  const [url, setUrl] = useState<string | null>(null)
  const path = tipo === 'dni' ? cliente.foto_dni : cliente.foto_negocio

  useEffect(() => {
    let revoke: string | null = null
    if (path)
      fetchBlobUrl(`/clientes/${cliente.id}/fotos/${tipo}`)
        .then((u) => setUrl((revoke = u)))
        .catch(() => setUrl(null))
    return () => {
      if (revoke) URL.revokeObjectURL(revoke)
    }
  }, [cliente.id, tipo, path])

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return (await api.post<Cliente>(`/clientes/${cliente.id}/fotos/${tipo}`, fd)).data
    },
    onSuccess: (c) => {
      qc.setQueryData(['cliente', cliente.id], c)
      toast.success('Foto guardada')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div>
      <div className="label">{tipo === 'dni' ? 'Foto del DNI' : 'Foto del negocio'}</div>
      <div className="flex aspect-[4/3] items-center justify-center overflow-hidden rounded-md border border-dashed border-stone-300 bg-stone-50">
        {url ? <img src={url} alt="" className="size-full object-cover" /> : <span className="text-xs text-stone-400">Sin foto</span>}
      </div>
      {canUpload && (
        <>
          <input
            ref={input}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            capture="environment"
            hidden
            onChange={(e) => e.target.files?.[0] && upload.mutate(e.target.files[0])}
          />
          <Button variant="secondary" size="sm" className="mt-2 w-full" loading={upload.isPending} onClick={() => input.current?.click()}>
            <Camera className="size-3.5" /> {path ? 'Cambiar' : 'Subir'}
          </Button>
        </>
      )}
    </div>
  )
}

function Dato({ label, value }: { label: string; value?: string | null }) {
  return (
    <div>
      <dt className="text-xs text-stone-500">{label}</dt>
      <dd className="text-sm">{value || '—'}</dd>
    </div>
  )
}

export function ClienteDetailPage() {
  const id = Number(useParams().id)
  const rol = useAuth((s) => s.user?.rol)
  const qc = useQueryClient()
  const [editar, setEditar] = useState(false)
  const [negra, setNegra] = useState(false)
  const [motivo, setMotivo] = useState('')

  const { data: c, isLoading } = useQuery({
    queryKey: ['cliente', id],
    queryFn: async () => (await api.get<Cliente>(`/clientes/${id}`)).data,
  })

  const { data: historial } = useQuery({
    queryKey: ['cliente', id, 'creditos'],
    queryFn: async () => (await api.get<CreditoListItem[]>(`/clientes/${id}/creditos`)).data,
  })

  const listaNegra = useMutation({
    mutationFn: async (valor: boolean) =>
      (await api.put<Cliente>(`/clientes/${id}/lista-negra`, { lista_negra: valor, motivo: valor ? motivo : null })).data,
    onSuccess: (data) => {
      qc.setQueryData(['cliente', id], data)
      qc.invalidateQueries({ queryKey: ['clientes'] })
      setNegra(false)
      toast.success('Cliente actualizado')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  if (isLoading || !c) return <Spinner />
  const isStaff = rol === 'ADMIN' || rol === 'CAJERO'

  return (
    <>
      <Link to="/clientes" className="mb-3 inline-flex items-center gap-1 text-sm text-stone-500 hover:text-stone-800">
        <ArrowLeft className="size-4" /> Clientes
      </Link>
      <PageHeader
        title={c.nombre_completo}
        subtitle={`DNI ${c.dni ?? '—'} · Cliente desde ${fecha(c.created_at)}`}
        actions={
          <>
            <Button variant="secondary" onClick={() => descargar(`/reportes/cliente/${c.id}?formato=pdf`, `estado_cuenta_${c.id}.pdf`, true)}>
              <FileText className="size-4" /> Estado de cuenta
            </Button>
            <Button variant="secondary" aria-label="Estado de cuenta en Excel" onClick={() => descargar(`/reportes/cliente/${c.id}?formato=xlsx`, `estado_cuenta_${c.id}.xlsx`, false)}>
              <FileSpreadsheet className="size-4" />
            </Button>
            {c.celular && (
              <a href={`https://wa.me/51${c.celular}`} target="_blank" rel="noreferrer">
                <Button variant="secondary">
                  <MessageCircle className="size-4" /> WhatsApp
                </Button>
              </a>
            )}
            {isStaff && (
              <Button variant="secondary" onClick={() => setEditar(true)}>
                <Pencil className="size-4" /> Editar
              </Button>
            )}
            {rol === 'ADMIN' &&
              (c.lista_negra ? (
                <Button variant="secondary" loading={listaNegra.isPending} onClick={() => listaNegra.mutate(false)}>
                  Quitar de lista negra
                </Button>
              ) : (
                <Button variant="danger" onClick={() => setNegra(true)}>
                  <Ban className="size-4" /> Lista negra
                </Button>
              ))}
          </>
        }
      />

      {c.lista_negra && (
        <div className="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <strong>En lista negra:</strong> {c.motivo_lista_negra}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <section className="card p-5 lg:col-span-2">
          <div className="mb-4 flex items-center gap-2">
            <h2 className="font-semibold">Datos del cliente</h2>
            <Badge tone={CALIF_TONE[c.calificacion]}>{c.calificacion}</Badge>
          </div>
          <dl className="grid gap-4 sm:grid-cols-3">
            <Dato label="Celular" value={[c.celular, c.celular2].filter(Boolean).join(' / ')} />
            <Dato label="Negocio" value={c.negocio} />
            <Dato label="Zona" value={c.zona?.nombre} />
            <Dato label="Dirección" value={c.direccion} />
            <Dato label="Referencia" value={c.referencia} />
            <Dato label="Cobrador" value={c.cobrador?.nombre} />
          </dl>
          {c.lat && c.lng && (
            <a
              className="mt-4 inline-flex items-center gap-1 text-sm text-brand-800 hover:underline"
              href={`https://www.google.com/maps?q=${c.lat},${c.lng}`}
              target="_blank"
              rel="noreferrer"
            >
              <MapPin className="size-4" /> Ver ubicación en el mapa
            </a>
          )}
          {c.observaciones && <p className="mt-4 rounded bg-stone-50 p-3 text-sm text-stone-700">{c.observaciones}</p>}
          {c.aval && (
            <>
              <h3 className="mt-6 mb-3 text-sm font-semibold">Aval / garante</h3>
              <dl className="grid gap-4 sm:grid-cols-4">
                <Dato label="Nombre" value={c.aval.nombres} />
                <Dato label="DNI" value={c.aval.dni} />
                <Dato label="Celular" value={c.aval.celular} />
                <Dato label="Parentesco" value={c.aval.parentesco} />
              </dl>
            </>
          )}
        </section>
        <section className="card grid grid-cols-2 gap-4 p-5 lg:grid-cols-1">
          <Foto cliente={c} tipo="dni" canUpload={rol !== 'ANALISTA'} />
          <Foto cliente={c} tipo="negocio" canUpload={rol !== 'ANALISTA'} />
        </section>
      </div>

      <section className="card mt-4">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3">
          <h2 className="font-semibold">Historial de créditos</h2>
          {isStaff && !c.lista_negra && (
            <Link to={`/creditos/nuevo?cliente_id=${c.id}`}>
              <Button size="sm">Nuevo crédito</Button>
            </Link>
          )}
        </div>
        {historial?.length ? <CreditosTable items={historial} showCliente={false} /> : <Empty>Sin créditos registrados.</Empty>}
      </section>

      <Modal open={editar} onClose={() => setEditar(false)} title="Editar cliente" wide>
        <ClienteForm
          cliente={c}
          onDone={(nc) => {
            qc.setQueryData(['cliente', id], nc)
            setEditar(false)
          }}
        />
      </Modal>
      <Modal open={negra} onClose={() => setNegra(false)} title="Agregar a lista negra">
        <Field label="Motivo *">
          <textarea className="input" rows={3} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
        </Field>
        <div className="mt-4 flex justify-end">
          <Button variant="danger" disabled={!motivo.trim()} loading={listaNegra.isPending} onClick={() => listaNegra.mutate(true)}>
            Confirmar
          </Button>
        </div>
      </Modal>
    </>
  )
}
