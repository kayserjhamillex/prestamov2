/**
 * Gráficos SVG livianos (sin dependencias).
 * Reglas: un solo eje Y, barras ≤ 24px con extremo redondeado de 4px y base recta, líneas de 2px,
 * grilla tenue, tooltip al pasar el mouse, leyenda con ≥ 2 series y vista de tabla siempre disponible.
 * Paleta validada (scripts/validate_palette.js): azul #257de0 / naranja #f47230; rampa ordinal azul de 5 pasos.
 */
import clsx from 'clsx'
import { Table2 } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'

export const SERIE = { azul: '#257de0', naranja: '#f47230', gris: '#a8a29e' }
export const RAMPA_ATRASO = ['#84b9f3', '#519ced', '#2370cd', '#1757ac', '#0e3d7e']

type Fmt = (v: number) => string

function niceMax(v: number): number {
  if (v <= 0) return 1
  const exp = Math.pow(10, Math.floor(Math.log10(v)))
  const f = v / exp
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp
}

const compact = (v: number) =>
  Math.abs(v) >= 1_000_000 ? `${(v / 1_000_000).toFixed(1)}M` : Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(v >= 10_000 ? 0 : 1)}k` : `${Math.round(v)}`

/** Path de una barra vertical con esquinas superiores redondeadas (base recta). */
function colPath(x: number, y: number, w: number, h: number, r = 4) {
  if (h <= 0) return ''
  const rr = Math.min(r, h, w / 2)
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`
}

/** Path de una barra horizontal con extremo derecho redondeado. */
function barPath(x: number, y: number, w: number, h: number, r = 4) {
  if (w <= 0) return ''
  const rr = Math.min(r, w, h / 2)
  return `M${x},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h - rr}Q${x + w},${y + h} ${x + w - rr},${y + h}H${x}Z`
}

export function ChartCard({
  titulo,
  subtitulo,
  children,
  tabla,
  leyenda,
}: {
  titulo: string
  subtitulo?: string
  children: ReactNode
  tabla: { columnas: string[]; filas: (string | number)[][] }
  leyenda?: { label: string; color: string; tipo?: 'barra' | 'linea' }[]
}) {
  const [verTabla, setVerTabla] = useState(false)
  return (
    <div className="card p-4">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-stone-800">{titulo}</h3>
          {subtitulo && <p className="text-xs text-stone-500">{subtitulo}</p>}
        </div>
        <button
          onClick={() => setVerTabla(!verTabla)}
          className={clsx('rounded p-1 text-stone-500 hover:bg-stone-100', verTabla && 'bg-stone-100 text-stone-800')}
          aria-label={verTabla ? 'Ver gráfico' : 'Ver tabla'}
          title={verTabla ? 'Ver gráfico' : 'Ver tabla'}
        >
          <Table2 className="size-4" />
        </button>
      </div>
      {leyenda && leyenda.length > 1 && !verTabla && (
        <div className="mb-2 flex flex-wrap gap-4 text-xs text-stone-600">
          {leyenda.map((l) => (
            <span key={l.label} className="inline-flex items-center gap-1.5">
              {l.tipo === 'linea' ? (
                <span className="inline-block h-0.5 w-4 rounded" style={{ background: l.color }} />
              ) : (
                <span className="inline-block size-2.5 rounded-sm" style={{ background: l.color }} />
              )}
              {l.label}
            </span>
          ))}
        </div>
      )}
      {verTabla ? (
        <div className="max-h-72 overflow-auto">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-white text-stone-500">
              <tr>
                {tabla.columnas.map((c, i) => (
                  <th key={c} className={clsx('py-1 font-medium', i ? 'text-right' : 'text-left')}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="tabular divide-y divide-stone-100">
              {tabla.filas.map((f, i) => (
                <tr key={i}>
                  {f.map((v, j) => (
                    <td key={j} className={clsx('py-1', j ? 'text-right' : 'text-left')}>
                      {v}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </div>
  )
}

interface Serie {
  key: string
  label: string
  color: string
  tipo: 'barra' | 'linea'
}

/** Columnas (y opcionalmente una línea de referencia) sobre un eje temporal/categórico. */
export function ColumnChart({
  data,
  xKey,
  xLabel,
  series,
  fmt,
  alto = 220,
}: {
  data: Record<string, string | number>[]
  xKey: string
  xLabel: (v: string) => string
  series: Serie[]
  fmt: Fmt
  alto?: number
}) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 640
  const pad = { t: 8, r: 8, b: 22, l: 40 }
  const iw = W - pad.l - pad.r
  const ih = alto - pad.t - pad.b
  const max = useMemo(() => niceMax(Math.max(0, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0)))), [data, series])
  const band = iw / Math.max(1, data.length)
  const barras = series.filter((s) => s.tipo === 'barra')
  const bw = Math.min(24, (band * 0.7) / Math.max(1, barras.length))
  const y = (v: number) => pad.t + ih - (v / max) * ih
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * max)
  const cada = Math.ceil(data.length / 8)
  const h = hover !== null ? data[hover] : null

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${alto}`} className="w-full" role="img" onMouseLeave={() => setHover(null)}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#e7e5e4" strokeWidth={t === 0 ? 1 : 0.5} />
            <text x={pad.l - 6} y={y(t) + 3} textAnchor="end" fontSize="10" fill="#78716c">
              {compact(t)}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const x0 = pad.l + i * band
          const grupo = barras.length * bw + (barras.length - 1) * 2
          return (
            <g key={i}>
              {hover === i && <rect x={x0} y={pad.t} width={band} height={ih} fill="#f5f5f4" />}
              {barras.map((s, j) => {
                const v = Number(d[s.key]) || 0
                const bx = x0 + (band - grupo) / 2 + j * (bw + 2)
                return <path key={s.key} d={colPath(bx, y(v), bw, pad.t + ih - y(v))} fill={s.color} />
              })}
              {i % cada === 0 && (
                <text x={x0 + band / 2} y={alto - 6} textAnchor="middle" fontSize="10" fill="#78716c">
                  {xLabel(String(d[xKey]))}
                </text>
              )}
              <rect x={x0} y={pad.t} width={band} height={ih} fill="transparent" onMouseEnter={() => setHover(i)} />
            </g>
          )
        })}
        {series
          .filter((s) => s.tipo === 'linea')
          .map((s) => (
            <g key={s.key} pointerEvents="none">
              <polyline
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                points={data.map((d, i) => `${pad.l + i * band + band / 2},${y(Number(d[s.key]) || 0)}`).join(' ')}
              />
              {hover !== null && (
                <circle
                  cx={pad.l + hover * band + band / 2}
                  cy={y(Number(data[hover][s.key]) || 0)}
                  r={4}
                  fill={s.color}
                  stroke="#fff"
                  strokeWidth={2}
                />
              )}
            </g>
          ))}
      </svg>
      {h && hover !== null && (
        <div
          className="pointer-events-none absolute top-0 z-10 rounded-md border border-stone-200 bg-white px-3 py-2 text-xs shadow-md"
          style={{
            left: `${((pad.l + hover * band + band / 2) / W) * 100}%`,
            transform: hover > data.length / 2 ? 'translateX(calc(-100% - 8px))' : 'translateX(8px)',
          }}
        >
          <div className="mb-1 font-medium text-stone-800">{xLabel(String(h[xKey]))}</div>
          {series.map((s) => (
            <div key={s.key} className="flex items-center justify-between gap-4">
              <span className="inline-flex items-center gap-1.5 text-stone-600">
                <span className="inline-block size-2 rounded-sm" style={{ background: s.color }} />
                {s.label}
              </span>
              <span className="tabular font-medium text-stone-900">{fmt(Number(h[s.key]) || 0)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/** Barras horizontales con valor al extremo. */
export function HBarChart({
  data,
  fmt,
  detalle,
}: {
  data: { label: string; value: number; color: string; extra?: string }[]
  fmt: Fmt
  detalle?: (d: { label: string; value: number; extra?: string }) => string
}) {
  const [hover, setHover] = useState<number | null>(null)
  const max = Math.max(1, ...data.map((d) => d.value))
  const W = 640
  const fila = 30
  const labelW = 120
  const valW = 96
  const iw = W - labelW - valW
  const alto = data.length * fila
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${alto}`} className="w-full" role="img" onMouseLeave={() => setHover(null)}>
        {data.map((d, i) => {
          const y0 = i * fila
          const w = (d.value / max) * iw
          return (
            <g key={d.label} onMouseEnter={() => setHover(i)}>
              <rect x={0} y={y0} width={W} height={fila} fill={hover === i ? '#f5f5f4' : 'transparent'} />
              <text x={labelW - 8} y={y0 + fila / 2 + 4} textAnchor="end" fontSize="11" fill="#44403c">
                {d.label.length > 18 ? d.label.slice(0, 17) + '…' : d.label}
              </text>
              <line x1={labelW} x2={labelW} y1={y0 + 4} y2={y0 + fila - 4} stroke="#d6d3d1" />
              <path d={barPath(labelW, y0 + (fila - 18) / 2, Math.max(w, d.value > 0 ? 2 : 0), 18)} fill={d.color} />
              <text x={labelW + w + 6} y={y0 + fila / 2 + 4} fontSize="11" fill="#1c1917" className="tabular">
                {fmt(d.value)}
              </text>
            </g>
          )
        })}
      </svg>
      {hover !== null && detalle && (
        <div
          className="pointer-events-none absolute right-2 z-10 rounded-md border border-stone-200 bg-white px-3 py-2 text-xs shadow-md"
          style={{ top: `${((hover * fila) / alto) * 100}%` }}
        >
          <div className="font-medium text-stone-800">{data[hover].label}</div>
          <div className="text-stone-600">{detalle(data[hover])}</div>
        </div>
      )}
    </div>
  )
}
