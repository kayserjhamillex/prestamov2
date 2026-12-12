import { useQuery } from '@tanstack/react-query'
import { useEffect, type ReactNode } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api } from '@/api/client'
import type { Rol, Usuario } from '@/api/types'
import { Layout } from '@/components/Layout'
import { Spinner } from '@/components/ui'
import { LoginPage } from '@/features/auth/LoginPage'
import { ClienteDetailPage } from '@/features/clientes/ClienteDetailPage'
import { ClientesPage } from '@/features/clientes/ClientesPage'
import { ConfigPage } from '@/features/config/ConfigPage'
import { CreditoDetailPage } from '@/features/creditos/CreditoDetailPage'
import { CreditosPage } from '@/features/creditos/CreditosPage'
import { NuevoCreditoPage } from '@/features/creditos/NuevoCreditoPage'
import { VerificarCreditoPage } from '@/features/public/VerificarCreditoPage'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { AlertasPage } from '@/features/alertas/AlertasPage'
import { ImportacionPage } from '@/features/importacion/ImportacionPage'
import { CajaPage } from '@/features/caja/CajaPage'
import { ReportesPage } from '@/features/reportes/ReportesPage'
import { CobrarPage } from '@/features/pagos/CobrarPage'
import { RutaPage } from '@/features/ruta/RutaPage'
import { PagosPage } from '@/features/pagos/PagosPage'
import { UsuariosPage } from '@/features/usuarios/UsuariosPage'
import { useAuth } from '@/stores/auth'

function RequireAuth({ children }: { children: ReactNode }) {
  const { accessToken, setUser } = useAuth()
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => (await api.get<Usuario>('/auth/me')).data,
    enabled: !!accessToken,
  })
  useEffect(() => {
    if (me.data) setUser(me.data)
  }, [me.data, setUser])
  if (!accessToken) return <Navigate to="/login" replace />
  if (me.isLoading) return <Spinner />
  return <>{children}</>
}

function RequireRole({ roles, children }: { roles: Rol[]; children: ReactNode }) {
  const rol = useAuth((s) => s.user?.rol)
  return rol && roles.includes(rol) ? <>{children}</> : <Navigate to="/" replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/verificar/credito/:token" element={<VerificarCreditoPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<Inicio />} />
        <Route path="clientes" element={<ClientesPage />} />
        <Route path="clientes/:id" element={<ClienteDetailPage />} />
        <Route path="creditos" element={<CreditosPage />} />
        <Route
          path="creditos/nuevo"
          element={
            <RequireRole roles={['ADMIN', 'CAJERO']}>
              <NuevoCreditoPage />
            </RequireRole>
          }
        />
        <Route path="creditos/:id" element={<CreditoDetailPage />} />
        <Route path="pagos" element={<PagosPage />} />
        <Route path="reportes" element={<ReportesPage />} />
        <Route path="alertas" element={<AlertasPage />} />
        <Route
          path="importacion"
          element={
            <RequireRole roles={['ADMIN']}>
              <ImportacionPage />
            </RequireRole>
          }
        />
        <Route
          path="ruta"
          element={
            <RequireRole roles={['ADMIN', 'CAJERO', 'COBRADOR']}>
              <RutaPage />
            </RequireRole>
          }
        />
        <Route
          path="caja"
          element={
            <RequireRole roles={['ADMIN', 'CAJERO', 'COBRADOR']}>
              <CajaPage />
            </RequireRole>
          }
        />
        <Route
          path="cobrar"
          element={
            <RequireRole roles={['ADMIN', 'CAJERO', 'COBRADOR']}>
              <CobrarPage />
            </RequireRole>
          }
        />
        <Route
          path="usuarios"
          element={
            <RequireRole roles={['ADMIN', 'CAJERO']}>
              <UsuariosPage />
            </RequireRole>
          }
        />
        <Route
          path="configuracion"
          element={
            <RequireRole roles={['ADMIN']}>
              <ConfigPage />
            </RequireRole>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

/** El cobrador trabaja en la calle: su inicio es la ruta del día. */
function Inicio() {
  const rol = useAuth((s) => s.user?.rol)
  return rol === 'COBRADOR' ? <Navigate to="/ruta" replace /> : <DashboardPage />
}
