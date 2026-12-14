import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertTriangle, CloudOff, MapPin, MessageCircle, Phone, RefreshCw, Search, Wifi } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import type { MedioPago, MotivoNoPago, Pago, RutaItem } from '@/api/types'
import { Badge, Button, Empty, Field, Modal, Spinner } from '@/components/ui'
import { EvidenciaPago, leerEvidencia } from '@/features/pagos/EvidenciaPago'
import { ReciboModal } from '@/features/pagos/ReciboModal'
import { fechaHora, money } from '@/lib/format'
import { descartar, encolar, esErrorDeRed, guardarRuta, hoyLima, leerRuta, nuevaKey, sincronizar, useOffline } from '@/lib/offline'
import { useAuth } from '@/stores/auth'

const MOTIVOS: Record<MotivoNoPago, string> = {
  NO_ESTABA: 'No estaba',
  SIN_DINERO: 'Sin dinero',
  PROMESA: 'Promete pagar',
  OTRO: 'Otro',
}

function gps(): Promise<{ lat?: number; lng?: number }> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve({})
    navigator.geolocation.getCurrentPosition(
      (p) => resolve({ lat: Number(p.coords.latitude.toFixed(7)), lng: Number(p.coords.longitude.toFixed(7)) }),
      () => resolve({}),
      { timeout: 4000, maximumAge: 120_000 },
    )
  })
}

function useRuta() {
  const userId = useAuth((s) => s.user?.id ?? 0)
  return useQuery({
    queryKey: ['ruta', 'hoy', userId],
    queryFn: async (): Promise<{ items: RutaItem[]; cache: string | null }> => {
      try {
        const { data } = await api.get<RutaItem[]>('/ruta/hoy')
        await guardarRuta(userId, data)
        return { items: data, cache: null }
      } catch (e) {
        const guardada = esErrorDeRed(e) ? await leerRuta(userId) : undefined
        if (guardada) return { items: guardada.items, cache: guardada.guardado }
        throw e
      }
    },
    retry: false,
    refetchOnReconnect: true,
  })
}

function CobroModal({ item, onClose, onPagado }: { item: RutaItem | null; onClose: () => void; onPagado: (p: Pago) => void }) {
  const userId = useAuth((s) => s.user?.id ?? 0)
  const [monto, setMonto] = useState('')
  const [medio, setMedio] = useState<MedioPago>('EFECTIVO')
  const [op, setOp] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [evidencia, setEvidencia] = useState<File | null>(null)
  const [key, setKey] = useState(nuevaKey)
  useEffect(() => {
    if (item) setMonto(Number(item.a_cobrar) > 0 ? item.a_cobrar : item.cuota)
    setMedio('EFECTIVO')
    setOp('')
    setEvidencia(null)
    setKey(nuevaKey())
  }, [item])
  if (!item) return null

  const registrar = async () => {
    setEnviando(true)
    try {
      const imagen = await leerEvidencia(evidencia)
      const body = {
        credito_id: item.credito_id,
        monto,
        medio,
        num_operacion: op || null,
        fecha: hoyLima(),
        idempotency_key: key,
        registrar_visita: true,
        evidencia_base64: imagen,
        ...await gps(),
      }
      if (navigator.onLine) {
        try {
          const { data } = await api.post<Pago>('/pagos', body)
          onPagado(data)
          onClose()
          return
        } catch (error) {
          if (!esErrorDeRed(error)) {
            toast.error(errorMessage(error))
            return
          }
        }
      }
      await encolar({
        key,
        tipo: 'pago',
        body,
        credito_id: item.credito_id,
        usuario_id: userId,
        monto,
        resumen: `Cobro ${money(monto)} · ${item.cliente}`,
      })
      toast.warning('Sin conexión: el cobro quedó guardado en el celular y se enviará al recuperar señal.')
      onClose()
    } catch {
      toast.error('No se pudo preparar o guardar el cobro en este dispositivo.')
    } finally {
      setEnviando(false)
    }
  }

  const atajos = [
    { label: `Cuota ${money(item.cuota)}`, v: item.cuota },
    ...(Number(item.a_cobrar) > Number(item.cuota) ? [{ label: `Todo lo vencido ${money(item.a_cobrar)}`, v: item.a_cobrar }] : []),
  ]
  return (
    <Modal open onClose={() => !enviando && onClose()} title={`Cobrar · ${item.cliente}`}>
      <div className="mb-3 grid grid-cols-3 gap-2 text-center text-xs">
        <div className="rounded bg-stone-50 p-2">
          <div className="text-stone-500">Vencido</div>
          <div className="tabular font-semibold">{money(item.vencido)}</div>
        </div>
        <div className="rounded bg-stone-50 p-2">
          <div className="text-stone-500">Mora</div>
          <div className={clsx('tabular font-semibold', Number(item.mora) > 0 && 'text-red-700')}>{money(item.mora)}</div>
        </div>
        <div className="rounded bg-stone-50 p-2">
          <div className="text-stone-500">Saldo</div>
          <div className="tabular font-semibold">{money(item.saldo)}</div>
        </div>
      </div>
      <div className="mb-2 flex flex-wrap gap-2">
        {atajos.map((a) => (
          <Button key={a.label} size="sm" variant={monto === a.v ? 'primary' : 'secondary'} onClick={() => setMonto(a.v)}>
            {a.label}
          </Button>
        ))}
      </div>
      <Field label="Monto recibido (S/)">
        <input className="input tabular text-3xl font-semibold" type="number" step="0.10" min="0" inputMode="decimal" value={monto} onChange={(e) => setMonto(e.target.value)} />
      </Field>
      <div className="mt-3 grid grid-cols-4 gap-1.5">
        {(['EFECTIVO', 'YAPE', 'PLIN', 'TRANSFERENCIA'] as MedioPago[]).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setMedio(m)}
            className={clsx(
              'rounded-md border px-1 py-2.5 text-xs font-medium',
              medio === m ? 'border-brand-800 bg-brand-50 text-brand-900' : 'border-stone-300 text-stone-600',
            )}
          >
            {m === 'TRANSFERENCIA' ? 'Transf.' : m.charAt(0) + m.slice(1).toLowerCase()}
          </button>
        ))}
      </div>
      {medio !== 'EFECTIVO' && (
        <div className="mt-3">
          <Field label={medio === 'TRANSFERENCIA' ? 'N.º de operación *' : 'N.º de operación'}>
            <input className="input" value={op} onChange={(e) => setOp(e.target.value)} />
          </Field>
        </div>
      )}
      <div className="mt-3">
        <EvidenciaPago key={item.credito_id} file={evidencia} onChange={setEvidencia} disabled={enviando} />
      </div>
      <p className="mt-3 text-xs text-stone-500">
        El sistema aplica primero la mora y luego las cuotas más antiguas. El comprobante se emite al registrarse en el servidor.
      </p>
      <Button
        className="mt-4 w-full py-3 text-base"
        disabled={!(Number(monto) > 0) || (medio === 'TRANSFERENCIA' && !op.trim())}
        loading={enviando}
        onClick={registrar}
      >
        Registrar cobro {Number(monto) > 0 && money(monto)}
      </Button>
    </Modal>
  )
}

function NoPagoModal({ item, onClose, onDone }: { item: RutaItem | null; onClose: () => void; onDone: () => void }) {
  const userId = useAuth((s) => s.user?.id ?? 0)
  const [motivo, setMotivo] = useState<MotivoNoPago>('NO_ESTABA')
  const [promesa, setPromesa] = useState('')
  const [montoPromesa, setMontoPromesa] = useState('')
  const [obs, setObs] = useState('')
  const [enviando, setEnviando] = useState(false)
  useEffect(() => {
    setMotivo('NO_ESTABA')
    setPromesa('')
    setMontoPromesa('')
    setObs('')
  }, [item])
  if (!item) return null
  const guardar = async () => {
    setEnviando(true)
    const body = {
      credito_id: item.credito_id,
      motivo,
      fecha: hoyLima(),
      fecha_promesa: motivo === 'PROMESA' ? promesa : null,
      monto_promesa: motivo === 'PROMESA' && montoPromesa ? montoPromesa : null,
      observacion: obs || null,
      idempotency_key: nuevaKey(),
      ...(await gps()),
    }
    const guardarLocal = async () => {
      await encolar({ key: body.idempotency_key, tipo: 'visita', body, credito_id: item.credito_id, usuario_id: userId,
                      resumen: `${MOTIVOS[motivo]} · ${item.cliente}` }) // prettier-ignore
      toast.warning('Sin conexión: la visita se enviará al recuperar señal.')
    }
    try {
      if (!navigator.onLine) await guardarLocal()
      else {
        await api.post('/ruta/visitas', body)
        toast.success('Visita registrada')
      }
      onDone()
      onClose()
    } catch (e) {
      if (esErrorDeRed(e)) {
        await guardarLocal()
        onDone()
        onClose()
      } else toast.error(errorMessage(e))
    } finally {
      setEnviando(false)
    }
  }
  return (
    <Modal open onClose={onClose} title={`No pagó · ${item.cliente}`}>
      <div className="grid grid-cols-2 gap-2">
        {(Object.keys(MOTIVOS) as MotivoNoPago[]).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => setMotivo(m)}
            className={clsx(
              'rounded-md border px-2 py-3 text-sm font-medium',
              motivo === m ? 'border-brand-800 bg-brand-50 text-brand-900' : 'border-stone-300 text-stone-600',
            )}
          >
            {MOTIVOS[m]}
          </button>
        ))}
      </div>
      {motivo === 'PROMESA' && (
        <div className="mt-3 grid grid-cols-2 gap-3">
          <Field label="Fecha de pago *">
            <input className="input" type="date" min={hoyLima()} value={promesa} onChange={(e) => setPromesa(e.target.value)} />
          </Field>
          <Field label="Monto prometido">
            <input className="input tabular" type="number" step="0.10" min="0" value={montoPromesa} onChange={(e) => setMontoPromesa(e.target.value)} />
          </Field>
        </div>
      )}
      <div className="mt-3">
        <Field label="Observación">
          <input className="input" value={obs} onChange={(e) => setObs(e.target.value)} />
        </Field>
      </div>
      <Button className="mt-4 w-full" disabled={motivo === 'PROMESA' && !promesa} loading={enviando} onClick={guardar}>
        Guardar visita
      </Button>
    </Modal>
  )
}

function ClienteCard({ it, local, onCobrar, onNoPago }: { it: RutaItem; local?: string; onCobrar: () => void; onNoPago: () => void }) {
  const visitado = it.visita_hoy ?? local
  const mapa = it.lat && it.lng ? `https://www.google.com/maps/search/?api=1&query=${it.lat},${it.lng}` : null
  const wa = it.celular ? `https://wa.me/51${it.celular.replace(/\D/g, '').slice(-9)}` : null
  return (
    <div className={clsx('card p-4', visitado && 'opacity-60')}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate font-semibold">{it.cliente}</div>
          <div className="truncate text-xs text-stone-500">
            {[it.negocio, it.direccion].filter(Boolean).join(' · ') || 'Sin dirección'}
          </div>
          {it.referencia && <div className="truncate text-xs text-stone-400">Ref.: {it.referencia}</div>}
        </div>
        <div className="shrink-0 text-right">
          <div className="tabular text-xl font-bold text-brand-800">{money(it.a_cobrar)}</div>
          <div className="text-xs text-stone-500">cuota {money(it.cuota)}</div>
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-1">
        {it.dias_atraso > 0 && <Badge tone="red">{it.dias_atraso} días de atraso</Badge>}
        {it.cuotas_vencidas > 1 && <Badge tone="orange">{it.cuotas_vencidas} cuotas</Badge>}
        {Number(it.mora) > 0 && <Badge tone="red">Mora {money(it.mora)}</Badge>}
        {it.promesa_hoy && <Badge tone="blue">Prometió pagar hoy</Badge>}
        {visitado && (
          <Badge tone={visitado === 'NO_PAGO' ? 'yellow' : 'green'}>
            {visitado === 'PAGO' ? 'Pagó' : visitado === 'PARCIAL' ? 'Pago parcial' : visitado === 'COLA' ? 'Por enviar' : 'No pagó'}
          </Badge>
        )}
        {it.zona && <Badge>{it.zona}</Badge>}
      </div>
      <div className="mt-3 grid grid-cols-[1fr_1fr_auto_auto_auto] gap-2">
        <Button onClick={onCobrar}>Cobrar</Button>
        <Button variant="secondary" onClick={onNoPago}>
          No pagó
        </Button>
        {it.celular && (
          <a href={`tel:${it.celular}`} aria-label="Llamar">
            <Button variant="secondary" className="h-full px-3">
              <Phone className="size-4" />
            </Button>
          </a>
        )}
        {wa && (
          <a href={wa} target="_blank" rel="noreferrer" aria-label="WhatsApp">
            <Button variant="secondary" className="h-full px-3">
              <MessageCircle className="size-4" />
            </Button>
          </a>
        )}
        {mapa && (
          <a href={mapa} target="_blank" rel="noreferrer" aria-label="Mapa">
            <Button variant="secondary" className="h-full px-3">
              <MapPin className="size-4" />
            </Button>
          </a>
        )}
      </div>
    </div>
  )
}

function ColaPanel() {
  const { pendientes, sincronizando } = useOffline()
  const qc = useQueryClient()
  if (!pendientes.length) return null
  const rechazados = pendientes.filter((p) => p.error)
  return (
    <div className="card mb-4 border-amber-300 p-4">
      <div className="flex items-center justify-between">
        <div className="text-sm font-medium">
          {pendientes.length - rechazados.length} operación(es) por enviar
          {rechazados.length > 0 && <span className="text-red-700"> · {rechazados.length} rechazada(s)</span>}
        </div>
        <Button
          size="sm"
          variant="secondary"
          loading={sincronizando}
          onClick={async () => {
            const r = await sincronizar()
            if (r.enviados) qc.invalidateQueries({ queryKey: ['ruta'] })
          }}
        >
          <RefreshCw className="size-3.5" /> Enviar ahora
        </Button>
      </div>
      <ul className="mt-2 space-y-1 text-xs">
        {pendientes.map((p) => (
          <li key={p.key} className="flex items-center justify-between gap-2">
            <span className={clsx(p.error && 'text-red-700')}>
              {fechaHora(p.creado).slice(-5)} · {p.resumen}
              {p.error && ` — ${p.error}`}
            </span>
            {p.error && (
              <button className="text-stone-500 underline" onClick={() => descartar(p.key)}>
                Descartar
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function RutaPage() {
  const qc = useQueryClient()
  const { data, isLoading, error, refetch, isFetching } = useRuta()
  const { online, pendientes } = useOffline()
  const [q, setQ] = useState('')
  const [vista, setVista] = useState<'pendientes' | 'visitados'>('pendientes')
  const [cobrar, setCobrar] = useState<RutaItem | null>(null)
  const [noPago, setNoPago] = useState<RutaItem | null>(null)
  const [recibo, setRecibo] = useState<Pago | null>(null)

  const enCola = useMemo(() => new Map(pendientes.filter((p) => !p.error).map((p) => [p.credito_id, 'COLA'])), [pendientes])
  const items = data?.items ?? []
  const visitado = (it: RutaItem) => !!(it.visita_hoy || enCola.has(it.credito_id))
  const filtrados = items
    .filter((it) => (vista === 'pendientes' ? !visitado(it) : visitado(it)))
    .filter((it) => !q || `${it.cliente} ${it.direccion ?? ''} ${it.negocio ?? ''}`.toLowerCase().includes(q.toLowerCase()))
  const totalCobrar = items.reduce((s, it) => s + Number(it.a_cobrar), 0)
  const hechos = items.filter(visitado).length
  const recargar = () => qc.invalidateQueries({ queryKey: ['ruta'] })

  return (
    <div className="mx-auto max-w-2xl">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">Ruta de hoy</h1>
          <div className="text-xs text-stone-500">
            {hechos}/{items.length} visitados · por cobrar {money(totalCobrar)}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={clsx(
              'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium',
              online ? 'bg-green-50 text-green-800' : 'bg-amber-100 text-amber-900',
            )}
          >
            {online ? <Wifi className="size-3.5" /> : <CloudOff className="size-3.5" />}
            {online ? 'En línea' : 'Sin señal'}
          </span>
          <Button size="sm" variant="secondary" loading={isFetching} onClick={() => refetch()} aria-label="Actualizar">
            <RefreshCw className="size-3.5" />
          </Button>
        </div>
      </div>
      <div className="mb-3 h-2 overflow-hidden rounded-full bg-stone-200">
        <div className="h-full bg-brand-700 transition-all" style={{ width: `${items.length ? (hechos / items.length) * 100 : 0}%` }} />
      </div>
      {data?.cache && (
        <div className="mb-3 flex items-center gap-2 rounded bg-amber-50 px-3 py-2 text-xs text-amber-900">
          <AlertTriangle className="size-4 shrink-0" /> Mostrando la ruta guardada el {fechaHora(data.cache)}. Los montos pueden no
          incluir cobros de otros usuarios.
        </div>
      )}
      <ColaPanel />
      <div className="mb-3 flex gap-2">
        <div className="relative flex-1">
          <Search className="absolute top-2.5 left-3 size-4 text-stone-400" />
          <input className="input pl-9" placeholder="Buscar cliente o dirección" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="flex rounded-md border border-stone-300 p-0.5 text-sm">
          {(['pendientes', 'visitados'] as const).map((v) => (
            <button
              key={v}
              onClick={() => setVista(v)}
              className={clsx('rounded px-3 py-1.5 capitalize', vista === v ? 'bg-brand-800 text-white' : 'text-stone-600')}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
      {isLoading ? (
        <Spinner />
      ) : error ? (
        <Empty>{errorMessage(error)}</Empty>
      ) : !filtrados.length ? (
        <Empty>{vista === 'pendientes' ? '¡Ruta completada! No quedan clientes por visitar.' : 'Aún no hay visitas registradas hoy.'}</Empty>
      ) : (
        <div className="space-y-3">
          {filtrados.map((it) => (
            <ClienteCard
              key={it.credito_id}
              it={it}
              local={enCola.get(it.credito_id)}
              onCobrar={() => setCobrar(it)}
              onNoPago={() => setNoPago(it)}
            />
          ))}
        </div>
      )}
      <CobroModal
        item={cobrar}
        onClose={() => setCobrar(null)}
        onPagado={(p) => {
          setRecibo(p)
          recargar()
          qc.invalidateQueries({ queryKey: ['caja'] })
        }}
      />
      <NoPagoModal item={noPago} onClose={() => setNoPago(null)} onDone={recargar} />
      <ReciboModal pago={recibo} onClose={() => setRecibo(null)} />
    </div>
  )
}
