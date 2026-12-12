import { useQuery } from '@tanstack/react-query'
import axios from 'axios'
import { CheckCircle2, XCircle } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { Spinner } from '@/components/ui'
import { ESTADO_LABEL } from '@/components/ui'
import { fecha } from '@/lib/format'

interface Verificacion {
  empresa: string
  codigo: string
  cliente: string
  fecha_desembolso: string
  n_cuotas: number
  cuotas_pagadas: number
  estado: string
}

export function VerificarCreditoPage() {
  const { token } = useParams()
  const { data, isLoading, isError } = useQuery({
    queryKey: ['verificar', token],
    queryFn: async () => (await axios.get<Verificacion>(`/api/v1/public/verificar/credito/${token}`)).data,
    retry: false,
  })
  return (
    <div className="flex min-h-full items-center justify-center bg-stone-100 p-4">
      <div className="card w-full max-w-sm p-6 text-center">
        {isLoading ? (
          <Spinner />
        ) : isError || !data ? (
          <>
            <XCircle className="mx-auto size-10 text-red-600" />
            <p className="mt-3 font-medium">Documento no encontrado</p>
            <p className="text-sm text-stone-500">El código QR no corresponde a un crédito registrado.</p>
          </>
        ) : (
          <>
            <CheckCircle2 className="mx-auto size-10 text-brand-700" />
            <p className="mt-3 text-sm text-stone-500">Crédito registrado en</p>
            <p className="text-lg font-semibold">{data.empresa}</p>
            <dl className="mt-4 space-y-1.5 text-left text-sm">
              {[
                ['Código', data.codigo],
                ['Cliente', data.cliente],
                ['Desembolso', fecha(data.fecha_desembolso)],
                ['Cuotas pagadas', `${data.cuotas_pagadas} de ${data.n_cuotas}`],
                ['Estado', ESTADO_LABEL[data.estado] ?? data.estado],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between border-b border-stone-100 pb-1.5">
                  <dt className="text-stone-500">{k}</dt>
                  <dd className="font-medium">{v}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </div>
    </div>
  )
}
