import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Trash2 } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import type { Categoria, Empresa, Feriado, Parametro, Plan, Serie, TramoMora, Zona } from '@/api/types'
import { Badge, Button, Field, PageHeader, Spinner } from '@/components/ui'
import { fecha, money, pct } from '@/lib/format'

const TABS = ['Empresa', 'Parámetros', 'Plazos y tasas', 'Mora', 'Zonas', 'Feriados', 'Series', 'Gastos'] as const
type Tab = (typeof TABS)[number]

function useCatalog<T>(path: string) {
  const qc = useQueryClient()
  const key = ['config', path]
  const query = useQuery({ queryKey: key, queryFn: async () => (await api.get<T[]>(`/config/${path}`)).data })
  const onError = (e: unknown) => toast.error(errorMessage(e))
  const done = (msg: string) => () => {
    qc.invalidateQueries({ queryKey: key })
    toast.success(msg)
  }
  const create = useMutation({ mutationFn: (body: object) => api.post(`/config/${path}`, body), onSuccess: done('Agregado'), onError })
  const update = useMutation({
    mutationFn: ({ key: k, body }: { key: string | number; body: object }) => api.put(`/config/${path}/${k}`, body),
    onSuccess: done('Actualizado'),
    onError,
  })
  const remove = useMutation({ mutationFn: (k: string | number) => api.delete(`/config/${path}/${k}`), onSuccess: done('Eliminado'), onError })
  return { ...query, create, update, remove }
}

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <table className="w-full text-sm">
      <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
        <tr>
          {head.map((h) => (
            <th key={h} className="px-3 py-2 font-medium">
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y divide-stone-100">{children}</tbody>
    </table>
  )
}

const td = 'px-3 py-2'

function EmpresaTab() {
  const qc = useQueryClient()
  const { data } = useQuery({ queryKey: ['config', 'empresa'], queryFn: async () => (await api.get<Empresa>('/config/empresa')).data })
  const [f, setF] = useState<Empresa | null>(null)
  useEffect(() => setF(data ?? null), [data])
  const save = useMutation({
    mutationFn: async () => (await api.put<Empresa>('/config/empresa', f)).data,
    onSuccess: (d) => {
      qc.setQueryData(['config', 'empresa'], d)
      toast.success('Datos guardados')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const logo = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData()
      fd.append('file', file)
      return (await api.post<Empresa>('/config/empresa/logo', fd)).data
    },
    onSuccess: (d) => {
      qc.setQueryData(['config', 'empresa'], d)
      toast.success('Logo actualizado')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  if (!f) return <Spinner />
  const set = (k: keyof Empresa) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_220px]">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="RUC">
          <input className="input" maxLength={11} value={f.ruc} onChange={set('ruc')} />
        </Field>
        <Field label="Razón social">
          <input className="input" value={f.razon_social} onChange={set('razon_social')} />
        </Field>
        <Field label="Nombre comercial">
          <input className="input" value={f.nombre_comercial} onChange={set('nombre_comercial')} />
        </Field>
        <Field label="Teléfono">
          <input className="input" value={f.telefono} onChange={set('telefono')} />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Dirección">
            <input className="input" value={f.direccion} onChange={set('direccion')} />
          </Field>
        </div>
        <div className="sm:col-span-2">
          <Field label="Texto del contrato / pagaré" hint="Variables: {cliente}, {dni}, {monto}, {cuotas}, {cuota}, {total}, {fecha}">
            <textarea className="input font-mono text-xs" rows={8} value={f.texto_contrato ?? ''} onChange={set('texto_contrato')} />
          </Field>
        </div>
        <div>
          <Button loading={save.isPending} onClick={() => save.mutate()}>
            Guardar
          </Button>
        </div>
      </div>
      <div>
        <div className="label">Logo</div>
        <div className="flex aspect-square items-center justify-center rounded-md border border-dashed border-stone-300 bg-stone-50 p-3">
          {f.logo_path ? (
            <img src={`/api/v1/public/logo?v=${encodeURIComponent(f.logo_path)}`} alt="Logo" className="max-h-full object-contain" />
          ) : (
            <span className="text-xs text-stone-400">Sin logo</span>
          )}
        </div>
        <label className="mt-2 block">
          <input type="file" accept="image/png,image/jpeg,image/webp" className="text-xs" onChange={(e) => e.target.files?.[0] && logo.mutate(e.target.files[0])} />
        </label>
      </div>
    </div>
  )
}

const PARAM_LABEL: Record<string, string> = {
  tasa_base: 'Tasa base (fracción)',
  cuotas_base: 'Cuotas base',
  redondeo_paso: 'Paso de redondeo (S/)',
  redondeo_modo: 'Modo de redondeo',
  tope_tea_referencial: 'Tope TEA referencial (fracción)',
  pago_anticipado_habilitado: 'Pago anticipado habilitado',
  pago_anticipado_descuento: 'Descuento de interés no devengado (fracción)',
  sbs_rangos: 'Rangos SBS (días máx.)',
  dias_gracia_mora: 'Días de gracia de mora',
  tope_mora_cuota: 'Tope de mora por cuota (S/)',
  tope_mora_credito: 'Tope de mora por crédito (S/)',
  alerta_atraso_dias: 'Alerta de atraso (días)',
  alerta_por_terminar_cuotas: 'Créditos por terminar (cuotas)',
  whatsapp_webhook_url: 'Webhook WhatsApp / N8N',
}

function ParametroRow({ p }: { p: Parametro }) {
  const qc = useQueryClient()
  const isObj = typeof p.valor === 'object' && p.valor !== null
  const [v, setV] = useState(isObj ? JSON.stringify(p.valor) : String(p.valor))
  const save = useMutation({
    mutationFn: async () => {
      let valor: unknown = v
      if (isObj) valor = JSON.parse(v)
      else if (typeof p.valor === 'boolean') valor = v === 'true'
      else if (typeof p.valor === 'number') valor = Number(v)
      return api.put(`/config/parametros/${p.clave}`, { valor })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['config', 'parametros'] })
      toast.success('Parámetro actualizado')
    },
    onError: (e) => toast.error(e instanceof SyntaxError ? 'JSON inválido' : errorMessage(e)),
  })
  const dirty = v !== (isObj ? JSON.stringify(p.valor) : String(p.valor))
  return (
    <tr>
      <td className={td}>
        <div className="font-medium">{PARAM_LABEL[p.clave] ?? p.clave}</div>
        <div className="text-xs text-stone-500">{p.descripcion}</div>
      </td>
      <td className={clsx(td, 'w-72')}>
        {typeof p.valor === 'boolean' ? (
          <select className="input" value={v} onChange={(e) => setV(e.target.value)}>
            <option value="true">Sí</option>
            <option value="false">No</option>
          </select>
        ) : p.clave === 'redondeo_modo' ? (
          <select className="input" value={v} onChange={(e) => setV(e.target.value)}>
            <option value="CEIL">Hacia arriba (Excel)</option>
            <option value="HALF_UP">Al más cercano</option>
          </select>
        ) : (
          <input className="input font-mono text-xs" value={v} onChange={(e) => setV(e.target.value)} />
        )}
      </td>
      <td className={clsx(td, 'w-24')}>
        <Button size="sm" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate()}>
          Guardar
        </Button>
      </td>
    </tr>
  )
}

function ParametrosTab() {
  const { data } = useQuery({ queryKey: ['config', 'parametros'], queryFn: async () => (await api.get<Parametro[]>('/config/parametros')).data })
  if (!data) return <Spinner />
  return (
    <Table head={['Parámetro', 'Valor', '']}>
      {data.map((p) => (
        <ParametroRow key={p.clave} p={p} />
      ))}
    </Table>
  )
}

function PlanesTab() {
  const c = useCatalog<Plan>('planes')
  const [f, setF] = useState({ frecuencia: 'DIARIO', n_cuotas: '', tasa_total: '' })
  return (
    <>
      <Table head={['Frecuencia', 'N.º cuotas', 'Interés total', 'Estado', '']}>
        {c.data?.map((p) => (
          <tr key={p.id}>
            <td className={td}>{p.frecuencia}</td>
            <td className={clsx(td, 'tabular')}>{p.n_cuotas}</td>
            <td className={clsx(td, 'tabular')}>{pct(p.tasa_total)}</td>
            <td className={td}>{p.activo ? <Badge tone="green">Activo</Badge> : <Badge>Inactivo</Badge>}</td>
            <td className={clsx(td, 'text-right')}>
              <Button variant="ghost" size="sm" onClick={() => c.update.mutate({ key: p.id, body: { ...p, activo: !p.activo } })}>
                {p.activo ? 'Desactivar' : 'Activar'}
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <form
        className="mt-4 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          c.create.mutate({ ...f, n_cuotas: Number(f.n_cuotas), tasa_total: (Number(f.tasa_total) / 100).toFixed(6) })
        }}
      >
        <Field label="Frecuencia">
          <select className="input" value={f.frecuencia} onChange={(e) => setF({ ...f, frecuencia: e.target.value })}>
            <option>DIARIO</option>
            <option>SEMANAL</option>
            <option>QUINCENAL</option>
          </select>
        </Field>
        <Field label="N.º cuotas">
          <input className="input w-28" type="number" min={1} value={f.n_cuotas} onChange={(e) => setF({ ...f, n_cuotas: e.target.value })} required />
        </Field>
        <Field label="Interés total (%)">
          <input className="input w-32" type="number" step="0.01" min={0} value={f.tasa_total} onChange={(e) => setF({ ...f, tasa_total: e.target.value })} required />
        </Field>
        <Button type="submit" loading={c.create.isPending}>
          Agregar plazo
        </Button>
      </form>
    </>
  )
}

function MoraTab() {
  const c = useCatalog<TramoMora>('tramos-mora')
  const [f, setF] = useState({ dias_desde: '1', dias_hasta: '', monto_dia: '0.50' })
  return (
    <>
      <p className="mb-3 text-sm text-stone-600">Recargo fijo por día de atraso, por cada cuota vencida no pagada.</p>
      <Table head={['Desde (días)', 'Hasta (días)', 'Monto por día', '']}>
        {c.data?.map((t) => (
          <tr key={t.id}>
            <td className={clsx(td, 'tabular')}>{t.dias_desde}</td>
            <td className={clsx(td, 'tabular')}>{t.dias_hasta ?? 'En adelante'}</td>
            <td className={clsx(td, 'tabular')}>{money(t.monto_dia)}</td>
            <td className={clsx(td, 'text-right')}>
              <Button variant="ghost" size="sm" onClick={() => c.remove.mutate(t.id)}>
                <Trash2 className="size-3.5" />
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <form
        className="mt-4 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          c.create.mutate({ dias_desde: Number(f.dias_desde), dias_hasta: f.dias_hasta ? Number(f.dias_hasta) : null, monto_dia: f.monto_dia })
        }}
      >
        <Field label="Desde">
          <input className="input w-24" type="number" min={1} value={f.dias_desde} onChange={(e) => setF({ ...f, dias_desde: e.target.value })} />
        </Field>
        <Field label="Hasta (vacío = sin tope)">
          <input className="input w-32" type="number" min={1} value={f.dias_hasta} onChange={(e) => setF({ ...f, dias_hasta: e.target.value })} />
        </Field>
        <Field label="S/ por día">
          <input className="input w-28" type="number" step="0.10" min={0} value={f.monto_dia} onChange={(e) => setF({ ...f, monto_dia: e.target.value })} />
        </Field>
        <Button type="submit" loading={c.create.isPending}>
          Agregar tramo
        </Button>
      </form>
    </>
  )
}

function SimpleNameTab<T extends { id: number; nombre: string; activo: boolean }>({ path, label }: { path: string; label: string }) {
  const c = useCatalog<T>(path)
  const [nombre, setNombre] = useState('')
  return (
    <>
      <Table head={[label, 'Estado', '']}>
        {c.data?.map((z) => (
          <tr key={z.id}>
            <td className={clsx(td, 'font-medium')}>{z.nombre}</td>
            <td className={td}>{z.activo ? <Badge tone="green">Activo</Badge> : <Badge>Inactivo</Badge>}</td>
            <td className={clsx(td, 'text-right')}>
              <Button variant="ghost" size="sm" onClick={() => c.update.mutate({ key: z.id, body: { ...z, activo: !z.activo } })}>
                {z.activo ? 'Desactivar' : 'Activar'}
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <form
        className="mt-4 flex items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          c.create.mutate({ nombre }, { onSuccess: () => setNombre('') })
        }}
      >
        <Field label={`Nuevo: ${label.toLowerCase()}`}>
          <input className="input w-72" value={nombre} onChange={(e) => setNombre(e.target.value)} required />
        </Field>
        <Button type="submit" loading={c.create.isPending}>
          Agregar
        </Button>
      </form>
    </>
  )
}

function FeriadosTab() {
  const c = useCatalog<Feriado>('feriados')
  const [f, setF] = useState({ fecha: '', descripcion: '' })
  return (
    <>
      <p className="mb-3 text-sm text-stone-600">Los cronogramas diarios saltan domingos y estas fechas.</p>
      <Table head={['Fecha', 'Descripción', '']}>
        {c.data?.map((x) => (
          <tr key={x.fecha}>
            <td className={clsx(td, 'tabular')}>{fecha(x.fecha)}</td>
            <td className={td}>{x.descripcion}</td>
            <td className={clsx(td, 'text-right')}>
              <Button variant="ghost" size="sm" onClick={() => c.remove.mutate(x.fecha)}>
                <Trash2 className="size-3.5" />
              </Button>
            </td>
          </tr>
        ))}
      </Table>
      <form
        className="mt-4 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          c.create.mutate(f, { onSuccess: () => setF({ fecha: '', descripcion: '' }) })
        }}
      >
        <Field label="Fecha">
          <input className="input" type="date" value={f.fecha} onChange={(e) => setF({ ...f, fecha: e.target.value })} required />
        </Field>
        <Field label="Descripción">
          <input className="input w-72" value={f.descripcion} onChange={(e) => setF({ ...f, descripcion: e.target.value })} required />
        </Field>
        <Button type="submit" loading={c.create.isPending}>
          Agregar feriado
        </Button>
      </form>
    </>
  )
}

function SeriesTab() {
  const c = useCatalog<Serie>('series')
  return (
    <Table head={['Tipo', 'Serie', 'Último correlativo', 'Estado']}>
      {c.data?.map((s) => (
        <tr key={s.id}>
          <td className={td}>{s.tipo}</td>
          <td className={clsx(td, 'font-mono')}>{s.serie}</td>
          <td className={clsx(td, 'tabular')}>{String(s.correlativo).padStart(8, '0')}</td>
          <td className={td}>{s.activo ? <Badge tone="green">Activa</Badge> : <Badge>Inactiva</Badge>}</td>
        </tr>
      ))}
    </Table>
  )
}

export function ConfigPage() {
  const [tab, setTab] = useState<Tab>('Empresa')
  return (
    <>
      <PageHeader title="Configuración" subtitle="Empresa, tasas, mora, zonas y catálogos" />
      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-stone-200">
        {TABS.map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={clsx(
              '-mb-px border-b-2 px-3 py-2 text-sm whitespace-nowrap',
              tab === t ? 'border-brand-800 font-medium text-brand-900' : 'border-transparent text-stone-500 hover:text-stone-800',
            )}
          >
            {t}
          </button>
        ))}
      </div>
      <div className="card overflow-x-auto p-5">
        {tab === 'Empresa' && <EmpresaTab />}
        {tab === 'Parámetros' && <ParametrosTab />}
        {tab === 'Plazos y tasas' && <PlanesTab />}
        {tab === 'Mora' && <MoraTab />}
        {tab === 'Zonas' && <SimpleNameTab<Zona> path="zonas" label="Zona" />}
        {tab === 'Feriados' && <FeriadosTab />}
        {tab === 'Series' && <SeriesTab />}
        {tab === 'Gastos' && <SimpleNameTab<Categoria> path="categorias-gasto" label="Categoría de gasto" />}
      </div>
    </>
  )
}
