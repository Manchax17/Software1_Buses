export type Rol = "CLIENTE" | "ADMINISTRADOR";
export type EstadoGeneral = "ACTIVO" | "INACTIVO";
export type EstadoBus = "ACTIVO" | "EN_MANTENIMIENTO" | "INACTIVO";
export type EstadoSilla = "HABILITADA" | "INHABILITADA";
export type EstadoViaje =
  | "PROGRAMADO"
  | "EN_CURSO"
  | "FINALIZADO"
  | "CANCELADO";
export type EstadoCompra =
  | "PENDIENTE_PAGO"
  | "PAGADA"
  | "RECHAZADA"
  | "EXPIRADA"
  | "ABANDONADA";
export type EstadoReserva = "ACTIVA" | "CONFIRMADA" | "LIBERADA" | "EXPIRADA";
export type EstadoTiquete = "VENDIDO" | "CANCELADO";
export type EstadoPago = "PENDIENTE" | "APROBADO" | "RECHAZADO";
export type MetodoPago = "TARJETA" | "PSE";
export type EstadoFinancieroWompi =
  | "PENDIENTE"
  | "APROBADO"
  | "CONCILIACION_MANUAL";
export type EstadoOperativoWompi =
  | "PENDIENTE"
  | "EMITIDO"
  | "REVISION_MANUAL";
export type EstadoIncidenciaFinanciera = "PENDIENTE" | "RESUELTA";
export type EstadoSillaMapa =
  | "LIBRE"
  | "RESERVADA"
  | "OCUPADA"
  | "INHABILITADA";
// "PROPIA" sólo existe en la interfaz: el backend nunca envía ese estado, se
// deriva de las reservas de la compra pendiente del propio usuario.
export type SillaEstadoVisual = EstadoSillaMapa | "PROPIA";

export interface Usuario {
  id_usuario: number;
  nombre: string;
  correo: string;
  rol: Rol;
  estado: EstadoGeneral;
}

export interface GoogleChallenge {
  client_id: string;
  nonce: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  usuario: Usuario;
}

export interface Ciudad {
  id_ciudad: number;
  nombre: string;
}

export interface Ruta {
  id_ruta: number;
  id_origen: number;
  id_destino: number;
  origen: string;
  destino: string;
  distancia_km: string;
  duracion_estimada_min: number;
  tarifa_base: string;
  estado: EstadoGeneral;
}

export interface Bus {
  id_bus: number;
  placa: string;
  capacidad: number;
  estado: EstadoBus;
}

export interface Conductor {
  id_conductor: number;
  documento: string;
  nombre: string;
  licencia: string;
  estado: EstadoGeneral;
}

export interface Viaje {
  id_viaje: number;
  id_ruta: number;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  fecha_hora_llegada: string;
  estado: EstadoViaje;
  id_bus: number;
  placa_bus: string;
  capacidad_bus: number;
  id_conductor: number;
  nombre_conductor: string;
  tarifa_base: string;
  sillas_disponibles: number;
}

export interface SillaMapa {
  id_silla: number;
  numero: string;
  estado: EstadoSillaMapa;
}

export interface ViajeDetalle extends Viaje {
  sillas: SillaMapa[];
}

export interface Pasajero {
  id_pasajero: number;
  nombre: string;
  documento: string;
}

export interface Reserva {
  id_reserva: number;
  id_viaje: number;
  id_silla: number;
  numero_silla: string | null;
  estado: EstadoReserva;
  fecha_hora_expiracion: string;
}

export interface Compra {
  id_compra: number;
  id_usuario: number;
  fecha_hora: string;
  total: string;
  estado: EstadoCompra;
  id_viaje: number;
  pasajeros: Pasajero[];
  reservas: Reserva[];
}

export type EstadoFinancieroCompra =
  | "PENDIENTE"
  | "APROBADO"
  | "RECHAZADO"
  | "CONCILIACION_MANUAL";

// Compra activa del usuario según GET /api/compras/pendiente.
export interface CompraPendiente extends Compra {
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  fecha_hora_expiracion: string;
  estado_financiero: EstadoFinancieroCompra | null;
  puede_continuar: boolean;
  puede_abandonar: boolean;
  motivo_no_abandonable: string | null;
}

// Resultado de POST /api/compras/{id_compra}/abandonar.
export interface AbandonoCompra {
  id_compra: number;
  estado: EstadoCompra;
  abandonada: boolean;
  sillas_liberadas: number[];
  fecha_hora_abandono: string | null;
  mensaje: string;
}

export interface Tiquete {
  id_tiquete: number;
  codigo_tiquete: string;
  id_compra: number;
  id_viaje: number;
  id_pasajero: number;
  nombre_pasajero: string;
  documento_pasajero: string;
  id_silla: number;
  numero_silla: string;
  precio: string;
  estado: EstadoTiquete;
  emitido_en: string;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  fecha_hora_llegada: string;
  fecha_cancelacion?: string | null;
  porcentaje_reembolso?: string | null;
  monto_reembolso?: string | null;
}

export interface Pago {
  id_pago: number;
  id_compra: number;
  monto: string;
  metodo: MetodoPago;
  estado: EstadoPago;
  fecha_hora: string;
  referencia_pasarela: string;
  mensaje: string | null;
}

export interface WompiInicio {
  id_compra: number;
  referencia: string;
  monto_centavos: number;
  moneda: "COP";
  llave_publica: string;
  firma_integridad: string;
  entorno: "sandbox";
}

export interface WompiTicket {
  codigo_tiquete: string;
  id_silla: number;
  estado: string;
}

export interface WompiEstado {
  id_compra: number;
  referencia: string;
  estado_financiero: EstadoFinancieroWompi;
  estado_operativo: EstadoOperativoWompi;
  mensaje: string;
  tickets: WompiTicket[];
}

export type ResultadoConciliacionWompi =
  | "EMITIDO"
  | "REVISION_MANUAL"
  | "COBRO_ADICIONAL"
  | "REPETIDA"
  | "PENDIENTE"
  | "RECHAZADO"
  | "ERROR"
  | "ANULADO";

export interface WompiConciliacion {
  resultado: ResultadoConciliacionWompi;
  id_compra: number;
  referencia: string;
}

export interface IncidenciaFinanciera {
  id_incidencia: number;
  id_compra: number;
  referencia: string;
  // El identificador externo y el monto pertenecen al cobro concreto enlazado a
  // la incidencia, no necesariamente al primer intento de la compra.
  id_externo: string | null;
  monto_centavos: number;
  motivo: string;
  estado: EstadoIncidenciaFinanciera;
  creado_en: string;
}

export interface Cotizacion {
  id_tiquete: number;
  fecha_hora_salida: string;
  fecha_hora_consulta: string;
  anticipacion_horas: string;
  porcentaje_reembolso: string;
  monto_reembolso: string;
}

export interface Cancelacion {
  id_cancelacion: number;
  id_tiquete: number;
  fecha_hora: string;
  anticipacion_horas: string;
  porcentaje_reembolso: string;
  monto_reembolso: string;
  estado: "PROCESADA" | "RECHAZADA";
}


/** Contrato A4-A6. El backend enmascara documento antes de enviarlo. */
export interface PasajeroManifiesto {
  silla: string;
  nombre: string;
  documento: string;
  codigo_tiquete: string;
  estado: "VENDIDO";
}

export interface ManifiestoOut {
  id_viaje: number;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  fecha_hora_llegada: string;
  estado: EstadoViaje;
  id_bus: number;
  placa_bus: string;
  capacidad: number;
  id_conductor: number;
  nombre_conductor: string;
  vendidos: number;
  /** null cuando la capacidad es cero/inválida; nunca NaN ni Infinity. */
  ocupacion: number | null;
  inconsistencia: string | null;
  pasajeros: PasajeroManifiesto[];
}
