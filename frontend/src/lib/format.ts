const soles = new Intl.NumberFormat('es-PE', {
  style: 'currency',
  currency: 'PEN',
  minimumFractionDigits: 2,
})

export const money = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === '' ? '—' : soles.format(Number(v))

export const pct = (v: string | number | null | undefined, digits = 2) =>
  v === null || v === undefined ? '—' : `${(Number(v) * 100).toFixed(digits)} %`

export const fecha = (iso: string | null | undefined) => {
  if (!iso) return '—'
  const d = iso.length === 10 ? new Date(`${iso}T00:00:00`) : new Date(iso)
  return d.toLocaleDateString('es-PE', { timeZone: 'America/Lima', day: '2-digit', month: '2-digit', year: 'numeric' })
}

export const fechaHora = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString('es-PE', {
        timeZone: 'America/Lima',
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      })
    : '—'

export const ROL_LABEL: Record<string, string> = {
  ADMIN: 'Administrador',
  CAJERO: 'Cajero / Oficina',
  COBRADOR: 'Cobrador',
  ANALISTA: 'Analista',
}
