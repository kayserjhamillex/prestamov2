import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, errorMessage } from '@/api/client'
import { useZonas } from '@/api/hooks'
import type { Page, Rol, Usuario } from '@/api/types'
import { Badge, Button, Empty, Field, Modal, PageHeader, Spinner } from '@/components/ui'
import { fechaHora, ROL_LABEL } from '@/lib/format'
import { useAuth } from '@/stores/auth'

const ROLES: Rol[] = ['ADMIN', 'CAJERO', 'COBRADOR', 'ANALISTA']

function UsuarioForm({ usuario, onDone }: { usuario?: Usuario; onDone: () => void }) {
  const qc = useQueryClient()
  const { data: zonas } = useZonas()
  const [f, setF] = useState({
    username: usuario?.username ?? '',
    nombre: usuario?.nombre ?? '',
    celular: usuario?.celular ?? '',
    rol: usuario?.rol ?? ('COBRADOR' as Rol),
    password: '',
    activo: usuario?.activo ?? true,
    zona_ids: usuario?.zonas.map((z) => z.id) ?? [],
  })
  const save = useMutation({
    mutationFn: async () => {
      const base = { nombre: f.nombre, celular: f.celular || null, rol: f.rol, zona_ids: f.zona_ids }
      if (usuario) await api.patch(`/usuarios/${usuario.id}`, { ...base, activo: f.activo })
      else await api.post('/usuarios', { ...base, username: f.username, password: f.password })
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['usuarios'] })
      toast.success('Usuario guardado')
      onDone()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const toggleZona = (id: number) =>
    setF((s) => ({ ...s, zona_ids: s.zona_ids.includes(id) ? s.zona_ids.filter((z) => z !== id) : [...s.zona_ids, id] }))

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Usuario">
          <input className="input" disabled={!!usuario} value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} required />
        </Field>
        <Field label="Nombre completo">
          <input className="input" value={f.nombre} onChange={(e) => setF({ ...f, nombre: e.target.value })} required />
        </Field>
        <Field label="Rol">
          <select className="input" value={f.rol} onChange={(e) => setF({ ...f, rol: e.target.value as Rol })}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROL_LABEL[r]}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Celular">
          <input className="input" value={f.celular} onChange={(e) => setF({ ...f, celular: e.target.value })} />
        </Field>
        {!usuario && (
          <Field label="Contraseña" hint="Mínimo 8 caracteres, con letras y números">
            <input className="input" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} required />
          </Field>
        )}
        {usuario && (
          <label className="flex items-center gap-2 self-end pb-2 text-sm">
            <input type="checkbox" checked={f.activo} onChange={(e) => setF({ ...f, activo: e.target.checked })} /> Activo
          </label>
        )}
      </div>
      {f.rol === 'COBRADOR' && (
        <div>
          <div className="label">Zonas asignadas</div>
          <div className="flex flex-wrap gap-2">
            {zonas?.map((z) => (
              <label key={z.id} className="flex items-center gap-1.5 rounded border border-stone-200 px-2 py-1 text-sm">
                <input type="checkbox" checked={f.zona_ids.includes(z.id)} onChange={() => toggleZona(z.id)} />
                {z.nombre}
              </label>
            ))}
            {!zonas?.length && <span className="text-sm text-stone-500">Cree zonas en Configuración.</span>}
          </div>
        </div>
      )}
      <div className="flex justify-end">
        <Button type="submit" loading={save.isPending}>
          Guardar
        </Button>
      </div>
    </form>
  )
}

export function UsuariosPage() {
  const isAdmin = useAuth((s) => s.user?.rol === 'ADMIN')
  const [edit, setEdit] = useState<Usuario | 'nuevo' | null>(null)
  const [reset, setReset] = useState<Usuario | null>(null)
  const [pw, setPw] = useState('')
  const { data, isLoading } = useQuery({
    queryKey: ['usuarios', 'lista'],
    queryFn: async () => (await api.get<Page<Usuario>>('/usuarios', { params: { size: 200 } })).data,
  })
  const doReset = useMutation({
    mutationFn: async () => api.post(`/usuarios/${reset!.id}/reset-password`, { password: pw }),
    onSuccess: () => {
      toast.success('Contraseña restablecida')
      setReset(null)
      setPw('')
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <>
      <PageHeader
        title="Usuarios"
        subtitle="Accesos y zonas de los cobradores"
        actions={
          isAdmin && (
            <Button onClick={() => setEdit('nuevo')}>
              <Plus className="size-4" /> Nuevo usuario
            </Button>
          )
        }
      />
      <div className="card overflow-x-auto">
        {isLoading ? (
          <Spinner />
        ) : !data?.items.length ? (
          <Empty>Sin usuarios</Empty>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-stone-50 text-left text-xs text-stone-500 uppercase">
              <tr>
                <th className="px-4 py-2.5 font-medium">Nombre</th>
                <th className="px-4 py-2.5 font-medium">Usuario</th>
                <th className="px-4 py-2.5 font-medium">Rol</th>
                <th className="px-4 py-2.5 font-medium">Zonas</th>
                <th className="px-4 py-2.5 font-medium">Último acceso</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100">
              {data.items.map((u) => (
                <tr key={u.id}>
                  <td className="px-4 py-2.5 font-medium">
                    {u.nombre} {!u.activo && <Badge>Inactivo</Badge>}
                  </td>
                  <td className="px-4 py-2.5">{u.username}</td>
                  <td className="px-4 py-2.5">{ROL_LABEL[u.rol]}</td>
                  <td className="px-4 py-2.5 text-stone-600">{u.zonas.map((z) => z.nombre).join(', ') || '—'}</td>
                  <td className="px-4 py-2.5 text-stone-600">{fechaHora(u.ultimo_login)}</td>
                  <td className="px-4 py-2.5 text-right whitespace-nowrap">
                    {isAdmin && (
                      <>
                        <Button variant="ghost" size="sm" onClick={() => setEdit(u)}>
                          Editar
                        </Button>
                        <Button variant="ghost" size="sm" onClick={() => setReset(u)} title="Restablecer contraseña">
                          <KeyRound className="size-3.5" />
                        </Button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit === 'nuevo' ? 'Nuevo usuario' : 'Editar usuario'}>
        {edit && <UsuarioForm usuario={edit === 'nuevo' ? undefined : edit} onDone={() => setEdit(null)} />}
      </Modal>
      <Modal open={!!reset} onClose={() => setReset(null)} title={`Restablecer contraseña · ${reset?.nombre ?? ''}`}>
        <Field label="Nueva contraseña" hint="Mínimo 8 caracteres, con letras y números">
          <input className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)} />
        </Field>
        <div className="mt-4 flex justify-end">
          <Button loading={doReset.isPending} onClick={() => doReset.mutate()}>
            Restablecer
          </Button>
        </div>
      </Modal>
    </>
  )
}
