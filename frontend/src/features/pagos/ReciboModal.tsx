import { ImageIcon, MessageCircle, Printer } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { downloadPdf } from '@/api/hooks'
import type { Pago } from '@/api/types'
import { Badge, Button, Modal } from '@/components/ui'
import { fechaHora, money } from '@/lib/format'

export function abrirComprobante(p: Pago, formato: 'ticket80' | 'ticket58' | 'a4') {
  return downloadPdf(`/pagos/${p.id}/comprobante.pdf?formato=${formato}`, `${p.comprobante}.pdf`, true).catch((e) =>
    toast.error(errorMessage(e)),
  )
}

function VerEvidencia({ pagoId }: { pagoId: number }) {
  const [visible, setVisible] = useState(false)
  const [url, setUrl] = useState<string>()
  const imagen = useQuery({
    queryKey: ['pago-evidencia', pagoId],
    queryFn: async () => (await api.get<Blob>(`/pagos/${pagoId}/evidencia`, { responseType: 'blob' })).data,
    enabled: visible,
    gcTime: 0,
    retry: false,
  })
  useEffect(() => {
    if (!visible || !imagen.data) {
      setUrl(undefined)
      return
    }
    const objectUrl = URL.createObjectURL(imagen.data)
    setUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [visible, imagen.data])

  return (
    <div className="mt-4 space-y-2">
      <Button size="sm" variant="secondary" onClick={() => setVisible(!visible)} aria-expanded={visible}>
        <ImageIcon className="size-4" /> {visible ? 'Ocultar evidencia' : 'Ver evidencia'}
      </Button>
      {visible && imagen.isFetching && <p role="status" className="text-sm">Cargando imagen…</p>}
      {visible && imagen.error && <p role="alert" className="text-sm text-red-700">{errorMessage(imagen.error)}</p>}
      {visible && url && <img src={url} alt="Evidencia del cobro" className="max-h-80 w-full rounded border border-stone-200 object-contain" />}
    </div>
  )
}

export function ReciboModal({ pago, onClose }: { pago: Pago | null; onClose: () => void }) {
  if (!pago) return null
  const cubiertas = pago.detalle.filter((d) => d.completo_cuota).map((d) => d.numero)
  return (
    <Modal open onClose={onClose} title={`Recibo ${pago.comprobante}`}>
      {pago.anulado && (
        <div className="mb-3 rounded bg-red-50 px-3 py-2 text-sm text-red-800">
          <strong>ANULADO</strong> · {pago.motivo_anulacion}
        </div>
      )}
      <div className="text-center">
        <div className="text-sm text-stone-500">{pago.cliente_nombre}</div>
        <div className="tabular my-1 text-3xl font-bold text-brand-800">{money(pago.monto)}</div>
        <div className="text-xs text-stone-500">
          {fechaHora(pago.fecha_hora)} · {pago.medio}
          {pago.num_operacion && ` · Op. ${pago.num_operacion}`}
        </div>
      </div>
      <dl className="tabular mt-4 grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm">
        {Number(pago.aplicado_mora) > 0 && (
          <>
            <dt className="text-stone-500">Mora</dt>
            <dd className="text-right">{money(pago.aplicado_mora)}</dd>
          </>
        )}
        <dt className="text-stone-500">Interés</dt>
        <dd className="text-right">{money(pago.aplicado_interes)}</dd>
        <dt className="text-stone-500">Capital</dt>
        <dd className="text-right">{money(pago.aplicado_capital)}</dd>
        {Number(pago.descuento) > 0 && (
          <>
            <dt className="text-stone-500">Descuento de interés</dt>
            <dd className="text-right">{money(pago.descuento)}</dd>
          </>
        )}
        <dt className="border-t border-stone-200 pt-1.5 text-stone-500">Saldo anterior</dt>
        <dd className="border-t border-stone-200 pt-1.5 text-right">{money(pago.saldo_anterior)}</dd>
        <dt className="font-medium">Saldo nuevo</dt>
        <dd className="text-right font-semibold">{money(pago.saldo_nuevo)}</dd>
        <dt className="text-stone-500">Cuotas restantes</dt>
        <dd className="text-right">{pago.cuotas_restantes}</dd>
      </dl>
      {cubiertas.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1">
          {cubiertas.map((n) => (
            <Badge key={n} tone="green">
              Cuota {n}
            </Badge>
          ))}
        </div>
      )}
      {pago.tiene_evidencia && <VerEvidencia key={pago.id} pagoId={pago.id} />}
      <div className="mt-5 grid grid-cols-3 gap-2">
        <Button variant="secondary" size="sm" onClick={() => abrirComprobante(pago, 'ticket80')}>
          <Printer className="size-3.5" /> Ticket 80
        </Button>
        <Button variant="secondary" size="sm" onClick={() => abrirComprobante(pago, 'ticket58')}>
          <Printer className="size-3.5" /> Ticket 58
        </Button>
        <Button variant="secondary" size="sm" onClick={() => abrirComprobante(pago, 'a4')}>
          <Printer className="size-3.5" /> A4
        </Button>
      </div>
      {pago.whatsapp_url ? (
        <a href={pago.whatsapp_url} target="_blank" rel="noreferrer" className="mt-2 block">
          <Button className="w-full bg-[#128c4a] hover:bg-[#0e7a3f]">
            <MessageCircle className="size-4" /> Enviar por WhatsApp
          </Button>
        </a>
      ) : (
        <p className="mt-3 text-center text-xs text-stone-500">El cliente no tiene celular registrado para WhatsApp.</p>
      )}
    </Modal>
  )
}
