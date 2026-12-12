import clsx from 'clsx'
import { BarChart3, Bell, Banknote, FileSpreadsheet, HandCoins, LayoutDashboard, LogOut, Menu, Receipt, Route, Settings, UserCog, Users, Wallet } from 'lucide-react'
import { toast } from 'sonner'
import { useOffline } from '@/lib/offline'
import { useState, type ComponentType } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import type { Rol } from '@/api/types'
import { ROL_LABEL } from '@/lib/format'
import { useAuth } from '@/stores/auth'

interface NavItem {
  to: string
  label: string
  icon: ComponentType<{ className?: string }>
  roles?: Rol[]
}

const NAV: NavItem[] = [
  { to: '/', label: 'Inicio', icon: LayoutDashboard },
  { to: '/ruta', label: 'Ruta de cobranza', icon: Route, roles: ['ADMIN', 'CAJERO', 'COBRADOR'] },
  { to: '/cobrar', label: 'Cobrar', icon: Banknote, roles: ['ADMIN', 'CAJERO', 'COBRADOR'] },
  { to: '/caja', label: 'Caja', icon: Wallet, roles: ['ADMIN', 'CAJERO', 'COBRADOR'] },
  { to: '/clientes', label: 'Clientes', icon: Users },
  { to: '/creditos', label: 'Créditos', icon: HandCoins },
  { to: '/pagos', label: 'Pagos', icon: Receipt },
  { to: '/reportes', label: 'Reportes', icon: BarChart3 },
  { to: '/alertas', label: 'Alertas', icon: Bell },
  { to: '/usuarios', label: 'Usuarios', icon: UserCog, roles: ['ADMIN', 'CAJERO'] },
  { to: '/importacion', label: 'Importar Excel', icon: FileSpreadsheet, roles: ['ADMIN'] },
  { to: '/configuracion', label: 'Configuración', icon: Settings, roles: ['ADMIN'] },
]

export function Layout() {
  const { user, refreshToken, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const { pendientes } = useOffline()

  const salir = async () => {
    const mias = pendientes.filter((p) => p.usuario_id === user?.id && !p.error).length
    if (mias) {
      toast.error(`Tiene ${mias} operación(es) guardadas sin señal. Envíelas desde la Ruta antes de cerrar sesión.`)
      return
    }
    if (refreshToken) await api.post('/auth/logout', { refresh_token: refreshToken }).catch(() => undefined)
    logout()
    navigate('/login')
  }

  const items = NAV.filter((n) => !n.roles || (user && n.roles.includes(user.rol)))

  return (
    <div className="flex h-full">
      <aside
        className={clsx(
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col bg-brand-900 text-brand-50 transition-transform lg:static lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="px-5 py-5">
          <div className="text-lg font-bold tracking-tight">CrediDiario</div>
          <div className="text-xs text-brand-100/70">Créditos diarios · Huancayo</div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                clsx(
                  'flex items-center gap-3 rounded-md px-3 py-2 text-sm transition',
                  isActive ? 'bg-white/15 font-medium text-white' : 'text-brand-100/80 hover:bg-white/10',
                )
              }
            >
              <Icon className="size-4" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-white/10 px-5 py-4 text-sm">
          <div className="font-medium">{user?.nombre}</div>
          <div className="text-xs text-brand-100/70">{user && ROL_LABEL[user.rol]}</div>
          <button onClick={salir} className="mt-3 flex items-center gap-2 text-xs text-brand-100/80 hover:text-white">
            <LogOut className="size-3.5" /> Cerrar sesión
          </button>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/30 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-stone-200 bg-white px-4 py-3 lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Menú" className="rounded p-1 hover:bg-stone-100">
            <Menu className="size-5" />
          </button>
          <span className="font-semibold">CrediDiario</span>
        </header>
        <main className="flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
