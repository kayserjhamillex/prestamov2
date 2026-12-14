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

export type EstadoCredito = 'VIGENTE' | 'EN_MORA' | 'VENCIDO' | 'CANCELADO' | 'REFINANCIADO' | 'CASTIGADO'
export type MedioPago = 'EFECTIVO' | 'YAPE' | 'PLIN' | 'TRANSFERENCIA'

export interface CuotaSimulada {
  numero: number
  fecha: string
  capital: string
  interes: string
  cuota: string
  saldo: string
}

export interface Simulacion {
  monto: string
  n_cuotas: number
  frecuencia: Frecuencia
  tasa_total: string
  interes_total: string
  total_pagar: string
  cuota: string
  capital_cuota: string
  interes_cuota: string
  ultima_cuota: string
  fecha_desembolso: string
  fecha_primera_cuota: string
  fecha_fin: string
  tem: string
  tea: string
  tcea: string
  tope_tea: string
  supera_tope_tea: boolean
  cronograma: CuotaSimulada[]
}

export interface Cuota {
  id: number
  numero: number
  fecha_vencimiento: string
  capital: string
  interes: string
  monto: string
  capital_pagado: string
  interes_pagado: string
  interes_descontado: string
  mora_pagada: string
  mora_condonada: string
  saldo: string
  estado: 'PENDIENTE' | 'PARCIAL' | 'PAGADA'
  fecha_pago: string | null
  dias_atraso: number
  mora_pendiente: string
}

export interface CreditoListItem {
  id: number
  codigo: string | null
  cliente: { id: number; dni: string | null; nombre_completo: string; celular: string | null; direccion: string | null; negocio: string | null }
  cobrador: { id: number; nombre: string } | null
  frecuencia: Frecuencia
  n_cuotas: number
  capital: string
  cuota: string
  total_pagar: string
  saldo: string
  cuotas_pagadas: number
  fecha_desembolso: string
  fecha_fin: string
  estado: EstadoCredito
  dias_atraso: number
  es_migrado: boolean
}

export interface Credito extends CreditoListItem {
  tasa_total: string
  interes_total: string
  saldo_capital: string
  saldo_interes: string
  fecha_primera_cuota: string
  tem: string | null
  tea: string | null
  tcea: string | null
  credito_origen_id: number | null
  saldo_refinanciado: string
  monto_entregado: string
  medio_desembolso: MedioPago
  num_operacion_desembolso: string | null
  observaciones: string | null
  token_publico: string
  created_at: string
  cuotas: Cuota[]
  mora_pendiente: string
  supera_tope_tea: boolean
}

export interface Liquidacion {
  fecha: string
  mora: string
  capital: string
  interes: string
  descuento: string
  total: string
  deuda_sin_descuento: string
}

export interface KardexItem {
  id: number
  fecha: string
  tipo: string
  cargo: string
  abono: string
  saldo: string
  pago_id: number | null
  glosa: string
}

export interface Distribucion {
  numero: number
  mora: string
  interes: string
  capital: string
  descuento: string
  completo_cuota: boolean
}

export interface PagoPreview {
  fecha: string
  monto: string
  mora: string
  interes: string
  capital: string
  descuento: string
  saldo_anterior: string
  saldo_nuevo: string
  deuda_total: string
  cuotas_restantes: number
  detalle: Distribucion[]
}

export interface Pago {
  tiene_evidencia?: boolean
  id: number
  comprobante: string
  credito: { id: number; codigo: string | null; cliente_id: number }
  cliente_nombre: string
  cliente_celular: string | null
  tipo: 'NORMAL' | 'CANCELACION_TOTAL'
  fecha_hora: string
  fecha_corte: string
  monto: string
  medio: MedioPago
  num_operacion: string | null
  aplicado_mora: string
  aplicado_interes: string
  aplicado_capital: string
  descuento: string
  saldo_anterior: string
  saldo_nuevo: string
  cuotas_restantes: number
  cobrador: { id: number; nombre: string }
  token_publico: string
  observacion: string | null
  anulado: boolean
  anulado_at: string | null
  motivo_anulacion: string | null
  detalle: Distribucion[]
  whatsapp_url: string | null
  comprobante_url: string
}

export type ConceptoMov = 'PAGO' | 'DESEMBOLSO' | 'GASTO' | 'TRANSFERENCIA' | 'ANULACION' | 'AJUSTE'

export interface CajaMovimiento {
  id: number
  fecha: string
  tipo: 'INGRESO' | 'EGRESO'
  concepto: ConceptoMov
  medio: MedioPago
  monto: string
  glosa: string
  pago_id: number | null
  credito_id: number | null
  categoria_id: number | null
}

export interface CajaSesion {
  id: number
  caja: { id: number; nombre: string; tipo: string }
  usuario: { id: number; nombre: string }
  fecha: string
  apertura_at: string
  cierre_at: string | null
  estado: 'ABIERTA' | 'CERRADA'
  monto_inicial: string
  esperado_efectivo: string | null
  esperado_yape: string | null
  esperado_plin: string | null
  esperado_transferencia: string | null
  contado_efectivo: string | null
  contado_yape: string | null
  contado_plin: string | null
  contado_transferencia: string | null
  diferencia: string | null
  observacion: string | null
}

export interface CajaSesionDetalle extends CajaSesion {
  resumen: {
    esperado: Record<MedioPago, string>
    esperado_digital: string
    ingresos: string
    egresos: string
    por_concepto: Record<string, string>
  }
  movimientos: CajaMovimiento[]
  arqueo: { denominacion: string; cantidad: number; subtotal: string }[]
}

export interface CajaActual {
  sesion: CajaSesionDetalle | null
  pendientes: number
  pendientes_monto: string
}

export interface Denominacion {
  valor: string
  tipo: string
  activo: boolean
}

export interface CategoriaGasto {
  id: number
  nombre: string
  activo: boolean
}

export interface RutaItem {
  credito_id: number
  codigo: string | null
  cliente_id: number
  cliente: string
  celular: string | null
  direccion: string | null
  referencia: string | null
  negocio: string | null
  zona: string | null
  lat: string | null
  lng: string | null
  cuota: string
  saldo: string
  vencido: string
  mora: string
  a_cobrar: string
  cuotas_vencidas: number
  dias_atraso: number
  estado: EstadoCredito
  frecuencia: string
  visita_hoy: 'PAGO' | 'PARCIAL' | 'NO_PAGO' | null
  promesa_hoy: boolean
}

export type MotivoNoPago = 'NO_ESTABA' | 'SIN_DINERO' | 'PROMESA' | 'OTRO'
