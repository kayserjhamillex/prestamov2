import { PageHeader } from '@/components/ui'
import { useAuth } from '@/stores/auth'

export function DashboardPage() {
  const user = useAuth((s) => s.user)
  return (
    <>
      <PageHeader title={`Hola, ${user?.nombre ?? ''}`} subtitle="Resumen del día" />
      <div className="card p-6 text-sm text-stone-600">
        Los indicadores de cartera, mora, cobranza y caja aparecerán aquí cuando se habiliten los módulos de créditos y pagos.
      </div>
    </>
  )
}
