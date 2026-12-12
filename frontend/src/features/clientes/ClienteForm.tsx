import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { api, errorMessage } from '@/api/client'
import { useCobradores, useZonas } from '@/api/hooks'
import type { Cliente } from '@/api/types'
import { Button, Field } from '@/components/ui'
import { useAuth } from '@/stores/auth'

const opt = (re: RegExp, msg: string) =>
  z
    .string()
    .trim()
    .refine((v) => v === '' || re.test(v), msg)

const schema = z.object({
  dni: z.string().trim().regex(/^\d{8}$/, 'El DNI debe tener 8 dígitos'),
  nombres: z.string().trim().min(2, 'Requerido'),
  apellidos: z.string().trim().min(2, 'Requerido'),
  celular: opt(/^9\d{8}$/, 'Celular de 9 dígitos que empiece con 9'),
  celular2: opt(/^9\d{8}$/, 'Celular de 9 dígitos que empiece con 9'),
  direccion: z.string().trim(),
  referencia: z.string().trim(),
  negocio: z.string().trim(),
  zona_id: z.string(),
  cobrador_id: z.string(),
  lat: opt(/^-?\d{1,2}(\.\d+)?$/, 'Latitud inválida'),
  lng: opt(/^-?\d{1,3}(\.\d+)?$/, 'Longitud inválida'),
  observaciones: z.string().trim(),
  con_aval: z.boolean(),
  aval_nombres: z.string().trim(),
  aval_dni: opt(/^\d{8}$/, 'DNI de 8 dígitos'),
  aval_celular: opt(/^9\d{8}$/, 'Celular inválido'),
  aval_parentesco: z.string().trim(),
})
type Form = z.infer<typeof schema>

const nul = (v: string) => (v === '' ? null : v)

export function ClienteForm({ cliente, onDone }: { cliente?: Cliente; onDone: (c: Cliente) => void }) {
  const qc = useQueryClient()
  const rol = useAuth((s) => s.user?.rol)
  const { data: zonas } = useZonas()
  const { data: cobradores } = useCobradores(rol !== 'COBRADOR')
  const {
    register,
    handleSubmit,
    watch,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<Form>({
    resolver: zodResolver(schema),
    defaultValues: {
      dni: cliente?.dni ?? '',
      nombres: cliente?.nombres ?? '',
      apellidos: cliente?.apellidos ?? '',
      celular: cliente?.celular ?? '',
      celular2: cliente?.celular2 ?? '',
      direccion: cliente?.direccion ?? '',
      referencia: cliente?.referencia ?? '',
      negocio: cliente?.negocio ?? '',
      zona_id: cliente?.zona_id ? String(cliente.zona_id) : '',
      cobrador_id: cliente?.cobrador_id ? String(cliente.cobrador_id) : '',
      lat: cliente?.lat ?? '',
      lng: cliente?.lng ?? '',
      observaciones: cliente?.observaciones ?? '',
      con_aval: !!cliente?.aval,
      aval_nombres: cliente?.aval?.nombres ?? '',
      aval_dni: cliente?.aval?.dni ?? '',
      aval_celular: cliente?.aval?.celular ?? '',
      aval_parentesco: cliente?.aval?.parentesco ?? '',
    },
  })

  const save = useMutation({
    mutationFn: async (v: Form) => {
      const body = {
        dni: v.dni,
        nombres: v.nombres,
        apellidos: v.apellidos,
        celular: nul(v.celular),
        celular2: nul(v.celular2),
        direccion: nul(v.direccion),
        referencia: nul(v.referencia),
        negocio: nul(v.negocio),
        zona_id: v.zona_id ? Number(v.zona_id) : null,
        cobrador_id: v.cobrador_id ? Number(v.cobrador_id) : null,
        lat: nul(v.lat),
        lng: nul(v.lng),
        observaciones: nul(v.observaciones),
        aval:
          v.con_aval && v.aval_nombres
            ? {
                nombres: v.aval_nombres,
                dni: nul(v.aval_dni),
                celular: nul(v.aval_celular),
                parentesco: nul(v.aval_parentesco),
                direccion: null,
              }
            : null,
      }
      const { data } = cliente
        ? await api.patch<Cliente>(`/clientes/${cliente.id}`, body)
        : await api.post<Cliente>('/clientes', body)
      return data
    },
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ['clientes'] })
      toast.success(cliente ? 'Cliente actualizado' : 'Cliente registrado')
      onDone(c)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const conAval = watch('con_aval')

  const ubicar = () => {
    if (!navigator.geolocation) return toast.error('El dispositivo no permite geolocalización')
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setValue('lat', p.coords.latitude.toFixed(7), { shouldValidate: true })
        setValue('lng', p.coords.longitude.toFixed(7), { shouldValidate: true })
      },
      () => toast.error('No se pudo obtener la ubicación'),
    )
  }

  return (
    <form onSubmit={handleSubmit((v) => save.mutate(v))} className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="DNI *" error={errors.dni?.message}>
          <input className="input tabular" inputMode="numeric" maxLength={8} {...register('dni')} />
        </Field>
        <Field label="Apellidos *" error={errors.apellidos?.message}>
          <input className="input uppercase" {...register('apellidos')} />
        </Field>
        <Field label="Nombres *" error={errors.nombres?.message}>
          <input className="input uppercase" {...register('nombres')} />
        </Field>
        <Field label="Celular" error={errors.celular?.message}>
          <input className="input tabular" inputMode="tel" maxLength={9} {...register('celular')} />
        </Field>
        <Field label="Celular 2" error={errors.celular2?.message}>
          <input className="input tabular" inputMode="tel" maxLength={9} {...register('celular2')} />
        </Field>
        <Field label="Negocio / actividad">
          <input className="input" {...register('negocio')} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Dirección">
            <input className="input" {...register('direccion')} />
          </Field>
        </div>
        <Field label="Referencia">
          <input className="input" {...register('referencia')} />
        </Field>
        <Field label="Zona de cobro">
          <select className="input" {...register('zona_id')}>
            <option value="">— Sin zona —</option>
            {zonas?.filter((z) => z.activo).map((z) => (
              <option key={z.id} value={z.id}>
                {z.nombre}
              </option>
            ))}
          </select>
        </Field>
        {rol !== 'COBRADOR' && (
          <Field label="Cobrador asignado">
            <select className="input" {...register('cobrador_id')}>
              <option value="">— Sin asignar —</option>
              {cobradores?.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.nombre}
                </option>
              ))}
            </select>
          </Field>
        )}
        <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
          <Field label="Latitud" error={errors.lat?.message}>
            <input className="input tabular" {...register('lat')} />
          </Field>
          <Field label="Longitud" error={errors.lng?.message}>
            <input className="input tabular" {...register('lng')} />
          </Field>
          <Button type="button" variant="secondary" size="sm" className="mb-0.5" onClick={ubicar}>
            GPS
          </Button>
        </div>
      </div>
      <Field label="Observaciones">
        <textarea className="input" rows={2} {...register('observaciones')} />
      </Field>

      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" {...register('con_aval')} /> Tiene aval / garante
      </label>
      {conAval && (
        <div className="grid gap-4 rounded-md bg-stone-50 p-4 sm:grid-cols-4">
          <div className="sm:col-span-2">
            <Field label="Nombre del aval">
              <input className="input uppercase" {...register('aval_nombres')} />
            </Field>
          </div>
          <Field label="DNI" error={errors.aval_dni?.message}>
            <input className="input" maxLength={8} {...register('aval_dni')} />
          </Field>
          <Field label="Celular" error={errors.aval_celular?.message}>
            <input className="input" maxLength={9} {...register('aval_celular')} />
          </Field>
          <Field label="Parentesco">
            <input className="input" {...register('aval_parentesco')} />
          </Field>
        </div>
      )}
      <div className="flex justify-end">
        <Button type="submit" loading={isSubmitting || save.isPending}>
          {cliente ? 'Guardar cambios' : 'Registrar cliente'}
        </Button>
      </div>
    </form>
  )
}
