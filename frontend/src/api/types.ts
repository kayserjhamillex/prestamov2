export type Rol = 'ADMIN' | 'CAJERO' | 'COBRADOR' | 'ANALISTA'
export type Frecuencia = 'DIARIO' | 'SEMANAL' | 'QUINCENAL'
export type Calificacion = 'NORMAL' | 'CPP' | 'DEFICIENTE' | 'DUDOSO' | 'PERDIDA'

export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
}

export interface ZonaMini {
  id: number
  nombre: string
}

export interface Usuario {
  id: number
  username: string
  nombre: string
  email: string | null
  celular: string | null
  rol: Rol
  activo: boolean
  ultimo_login: string | null
  zonas: ZonaMini[]
}

export interface Zona {
  id: number
  nombre: string
  descripcion: string | null
  activo: boolean
}

export interface Empresa {
  ruc: string
  razon_social: string
  nombre_comercial: string
  direccion: string
  telefono: string
  texto_contrato: string | null
  logo_path: string | null
}

export interface Parametro {
  clave: string
  valor: unknown
  descripcion: string
}

export interface Plan {
  id: number
  frecuencia: Frecuencia
  n_cuotas: number
  tasa_total: string
  activo: boolean
}

export interface TramoMora {
  id: number
  dias_desde: number
  dias_hasta: number | null
  monto_dia: string
}

export interface Feriado {
  fecha: string
  descripcion: string
}

export interface Serie {
  id: number
  tipo: string
  serie: string
  correlativo: number
  activo: boolean
}

export interface Categoria {
  id: number
  nombre: string
  activo: boolean
}

export interface Aval {
  id?: number
  dni: string | null
  nombres: string
  celular: string | null
  direccion: string | null
  parentesco: string | null
}

export interface ClienteListItem {
  id: number
  dni: string | null
  nombre_completo: string
  celular: string | null
  direccion: string | null
  negocio: string | null
  zona: ZonaMini | null
  cobrador: { id: number; nombre: string } | null
  calificacion: Calificacion
  lista_negra: boolean
  activo: boolean
}

export interface Cliente extends ClienteListItem {
  nombres: string
  apellidos: string
  celular2: string | null
  referencia: string | null
  zona_id: number | null
  cobrador_id: number | null
  lat: string | null
  lng: string | null
  foto_dni: string | null
  foto_negocio: string | null
  motivo_lista_negra: string | null
  observaciones: string | null
  aval: Aval | null
  created_at: string
}
