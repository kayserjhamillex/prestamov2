import clsx from 'clsx'
import {
  BarChart3,
  Bell,
  Banknote,
  FileSpreadsheet,
  HandCoins,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Receipt,
  Route,
  Settings,
  UserCog,
  Users,
  Wallet,
} from 'lucide-react'
import { toast } from 'sonner'
import { useOffline } from '@/lib/offline'
import { useState, type ComponentType, type ReactNode } from 'react'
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

const CLAVE_COLAPSADO = 'credidiario:sidebar-colapsado'

/** Etiqueta flotante a la derecha del ícono; solo en escritorio y con el menú contraído. */
function Tooltip({ visible, children }: { visible: boolean; children: ReactNode }) {
  if (!visible) return null
  return (
    <span
      role="tooltip"
      className="pointer-events-none absolute top-1/2 left-full z-50 ml-3 hidden -translate-y-1/2 rounded-md bg-stone-900 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-white shadow-lg lg:group-hover:block lg:group-focus-visible:block"
    >
      {children}
    </span>
  )
}

export function Layout() {
  const { user, refreshToken, logout } = useAuth()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [colapsado, setColapsado] = useState(() => localStorage.getItem(CLAVE_COLAPSADO) === '1')
  const alternar = () => {
    setColapsado((v) => {
      localStorage.setItem(CLAVE_COLAPSADO, v ? '0' : '1')
      return !v
    })
  }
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
          'fixed inset-y-0 left-0 z-40 flex w-60 flex-col bg-brand-900 text-brand-50 transition-[transform,width] duration-200 lg:relative lg:z-30 lg:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
          colapsado && 'lg:w-16',
        )}
      >
        <div className={clsx('flex items-start justify-between gap-2 px-5 py-5', colapsado && 'lg:flex-col lg:items-center lg:px-2')}>
          <div className={clsx(colapsado && 'lg:hidden')}>
            <div className="text-lg font-bold tracking-tight">CrediDiario</div>
            <div className="text-xs text-brand-100/70">Créditos diarios · Huancayo</div>
          </div>
          {colapsado && (
            <div className="hidden size-9 items-center justify-center rounded-md bg-white/10 text-sm font-bold lg:flex" aria-hidden>
              CD
            </div>
          )}
          <button
            onClick={alternar}
            aria-label={colapsado ? 'Expandir menú' : 'Contraer menú'}
            aria-expanded={!colapsado}
            className="group relative hidden rounded-md p-1.5 text-brand-100/70 hover:bg-white/10 hover:text-white lg:block"
          >
            {colapsado ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
            <Tooltip visible={colapsado}>Expandir menú</Tooltip>
          </button>
        </div>
        <nav className={clsx('flex-1 space-y-0.5 px-3', colapsado && 'lg:px-2')}>
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              onClick={() => setOpen(false)}
              className={({ isActive }) =>
                clsx(
                  'group relative flex items-center gap-3 rounded-md px-3 py-2 text-sm transition',
                  colapsado && 'lg:justify-center lg:px-0 lg:py-2.5',
                  isActive ? 'bg-white/15 font-medium text-white' : 'text-brand-100/80 hover:bg-white/10',
                )
              }
            >
              <Icon className={clsx('size-4 shrink-0', colapsado && 'lg:size-5')} />
              {/* Con el menú contraído el texto sigue en el DOM (sr-only) para lectores de pantalla. */}
              <span className={clsx(colapsado && 'lg:sr-only')}>{label}</span>
              <Tooltip visible={colapsado}>{label}</Tooltip>
            </NavLink>
          ))}
        </nav>
        <div className={clsx('border-t border-white/10 px-5 py-4 text-sm', colapsado && 'lg:flex lg:flex-col lg:items-center lg:px-2')}>
          <div className={clsx(colapsado && 'lg:hidden')}>
            <div className="font-medium">{user?.nombre}</div>
            <div className="text-xs text-brand-100/70">{user && ROL_LABEL[user.rol]}</div>
          </div>
          {colapsado && (
            <div className="group relative hidden lg:block">
              <div className="flex size-9 items-center justify-center rounded-full bg-white/15 text-sm font-semibold" aria-hidden>
                {user?.nombre?.trim().charAt(0).toUpperCase()}
              </div>
              <Tooltip visible>
                {user?.nombre} · {user && ROL_LABEL[user.rol]}
              </Tooltip>
            </div>
          )}
          <button
            onClick={salir}
            aria-label="Cerrar sesión"
            className={clsx(
              'group relative mt-3 flex items-center gap-2 text-xs text-brand-100/80 hover:text-white',
              colapsado && 'lg:rounded-md lg:p-2 lg:hover:bg-white/10',
            )}
          >
            <LogOut className={clsx('size-3.5', colapsado && 'lg:size-4')} />
            <span className={clsx(colapsado && 'lg:sr-only')}>Cerrar sesión</span>
            <Tooltip visible={colapsado}>Cerrar sesión</Tooltip>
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
