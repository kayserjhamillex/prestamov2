import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, BellRing, CalendarClock, RefreshCw } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '@/api/client'
import { ChartCard, ColumnChart, HBarChart, RAMPA_ATRASO, SERIE } from '@/components/charts'
import { PageHeader, Spinner, Stat } from '@/components/ui'
import { fecha, money, pct } from '@/lib/format'
import { useAuth } from '@/stores/auth'

interface Dashboard {
  fecha: string
  kpis: {
    cartera_capital: string
    cartera_total: string
    creditos_activos: number
    clientes_activos: number
    mora_pct: string
    riesgo_pct: string
    creditos_en_mora: number
    cobrado_hoy: string
    programado_hoy: string
    efectividad_hoy: string
    colocado_mes: string
    creditos_mes: number
    caja_efectivo: string
    caja_digital: string
    cajas_abiertas: number
  }
  cobranza_30d: { fecha: string; programado: string; cobrado: string }[]
  colocacion_12m: { mes: string; capital: string; n: number }[]
  aging: { tramo: string; n: number; saldo_capital: string }[]
  por_zona: { zona: string; saldo_capital: string }[]
  alertas: { VENCE_HOY: number; ATRASO: number; RENOVACION: number }
}

const MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'set', 'oct', 'nov', 'dic']
const mesLabel = (m: string) => `${MESES[Number(m.slice(5, 7)) - 1]} ${m.slice(2, 4)}`
const diaLabel = (d: string) => `${d.slice(8, 10)}/${d.slice(5, 7)}`
const soles0 = (v: number) => `S/ ${Math.round(v).toLocaleString('es-PE')}`

export function DashboardPage() {
  const user = useAuth((s) => s.user)
  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ['dashboard'],
    queryFn: async () => (await api.get<Dashboard>('/reportes/dashboard')).data,
    refetchInterval: 5 * 60_000,
  })

  if (isLoading || !data) return <Spinner />
  const k = data.kpis
  const zonas = data.por_zona.slice(0, 7)
  const otras = data.por_zona.slice(7).reduce((s, z) => s + Number(z.saldo_capital), 0)
  if (otras > 0) zonas.push({ zona: 'Otras', saldo_capital: String(otras) })
  const totalCartera = Number(k.cartera_capital) || 1

  return (
    <>
      <PageHeader
        title={`Hola, ${user?.nombre ?? ''}`}
        subtitle={`Resumen al ${fecha(data.fecha)}`}
        actions={
          <button onClick={() => refetch()} className="rounded p-2 text-stone-500 hover:bg-stone-100" aria-label="Actualizar">
            <RefreshCw className={isFetching ? 'size-4 animate-spin' : 'size-4'} />
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label={`Cartera · ${k.creditos_activos} créditos`} value={money(k.cartera_capital)} tone="green" />
        <Stat label={`Mora · ${k.creditos_en_mora} créditos`} value={pct(k.mora_pct)} tone={Number(k.mora_pct) > 0.1 ? 'red' : undefined} />
        <Stat label={`Cobrado hoy · ${pct(k.efectividad_hoy, 0)} de ${money(k.programado_hoy)}`} value={money(k.cobrado_hoy)} />
        <Stat label={`Colocado en el mes · ${k.creditos_mes} créditos`} value={money(k.colocado_mes)} />
        <Stat label={`Caja · ${k.cajas_abiertas} abierta(s) · digital ${money(k.caja_digital)}`} value={money(k.caja_efectivo)} />
      </div>

      {(data.alertas.VENCE_HOY > 0 || data.alertas.ATRASO > 0 || data.alertas.RENOVACION > 0) && (
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          {[
            { n: data.alertas.VENCE_HOY, label: 'vencen hoy', icon: CalendarClock, tipo: 'VENCE_HOY', cls: 'text-sky-800 bg-sky-50' },
            { n: data.alertas.ATRASO, label: 'con atraso para recordar', icon: AlertTriangle, tipo: 'ATRASO', cls: 'text-red-800 bg-red-50' },
            { n: data.alertas.RENOVACION, label: 'por terminar (renovación)', icon: BellRing, tipo: 'RENOVACION', cls: 'text-green-800 bg-green-50' },
          ].map(({ n, label, icon: Icon, tipo, cls }) => (
            <Link key={tipo} to={`/alertas?tipo=${tipo}`} className={`flex items-center gap-2 rounded-md px-3 py-2 text-sm hover:opacity-80 ${cls}`}>
              <Icon className="size-4" />
              <strong className="tabular">{n}</strong> {label}
            </Link>
          ))}
        </div>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <ChartCard
          titulo="Cobranza de los últimos 30 días"
          subtitulo="Cobrado por día frente a lo programado (cuotas que vencían ese día)"
          leyenda={[
            { label: 'Cobrado', color: SERIE.azul },
            { label: 'Programado', color: SERIE.naranja, tipo: 'linea' },
          ]}
          tabla={{
            columnas: ['Fecha', 'Programado', 'Cobrado'],
            filas: data.cobranza_30d.map((d) => [fecha(d.fecha), money(d.programado), money(d.cobrado)]),
          }}
        >
          <ColumnChart
            data={data.cobranza_30d}
            xKey="fecha"
            xLabel={diaLabel}
            fmt={(v) => money(v)}
            series={[
              { key: 'cobrado', label: 'Cobrado', color: SERIE.azul, tipo: 'barra' },
              { key: 'programado', label: 'Programado', color: SERIE.naranja, tipo: 'linea' },
            ]}
          />
        </ChartCard>

        <ChartCard
          titulo="Colocación de los últimos 12 meses"
          subtitulo="Capital desembolsado por mes"
          tabla={{
            columnas: ['Mes', 'Créditos', 'Capital'],
            filas: data.colocacion_12m.map((m) => [mesLabel(m.mes), m.n, money(m.capital)]),
          }}
        >
          <ColumnChart
            data={data.colocacion_12m}
            xKey="mes"
            xLabel={mesLabel}
            fmt={(v) => money(v)}
            series={[{ key: 'capital', label: 'Capital', color: SERIE.azul, tipo: 'barra' }]}
          />
        </ChartCard>

        <ChartCard
          titulo="Antigüedad de la deuda"
          subtitulo={`Saldo capital por días de atraso · en riesgo (> 30 días): ${pct(k.riesgo_pct)}`}
          tabla={{
            columnas: ['Tramo', 'Créditos', 'Saldo capital', '% cartera'],
            filas: data.aging.map((a) => [a.tramo, a.n, money(a.saldo_capital), pct(Number(a.saldo_capital) / totalCartera)]),
          }}
        >
          <HBarChart
            fmt={soles0}
            data={data.aging.map((a, i) => ({
              label: a.tramo,
              value: Number(a.saldo_capital),
              color: i === 0 ? SERIE.gris : RAMPA_ATRASO[i - 1],
              extra: `${a.n} créditos`,
            }))}
            detalle={(d) => `${money(d.value)} · ${d.extra} · ${pct(d.value / totalCartera)} de la cartera`}
          />
        </ChartCard>

        <ChartCard
          titulo="Cartera por zona"
          subtitulo="Saldo capital de créditos activos"
          tabla={{
            columnas: ['Zona', 'Saldo capital', '% cartera'],
            filas: data.por_zona.map((z) => [z.zona, money(z.saldo_capital), pct(Number(z.saldo_capital) / totalCartera)]),
          }}
        >
          {zonas.length ? (
            <HBarChart
              fmt={soles0}
              data={zonas.map((z) => ({ label: z.zona, value: Number(z.saldo_capital), color: SERIE.azul }))}
              detalle={(d) => `${money(d.value)} · ${pct(d.value / totalCartera)} de la cartera`}
            />
          ) : (
            <p className="py-8 text-center text-sm text-stone-500">Sin créditos activos.</p>
          )}
        </ChartCard>
      </div>
    </>
  )
}
