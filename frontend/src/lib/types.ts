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
  | "EXPIRADA";
export type EstadoReserva = "ACTIVA" | "CONFIRMADA" | "LIBERADA" | "EXPIRADA";
export type EstadoTiquete = "VENDIDO" | "CANCELADO";
export type EstadoPago = "PENDIENTE" | "APROBADO" | "RECHAZADO";
export type MetodoPago = "TARJETA" | "PSE";
export type EstadoSillaMapa =
  | "LIBRE"
  | "RESERVADA"
  | "OCUPADA"
  | "INHABILITADA";

export interface Usuario {
  id_usuario: number;
  nombre: string;
  correo: string;
  telefono: string | null;
  rol: Rol;
  estado: EstadoGeneral;
  creado_en: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  usuario: Usuario;
}

export interface Ciudad {
  id_ciudad: number;
  nombre: string;
  departamento: string;
  estado: EstadoGeneral;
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
  modelo: string | null;
  capacidad: number;
  estado: EstadoBus;
}

export interface Conductor {
  id_conductor: number;
  documento: string;
  nombre: string;
  licencia: string;
  telefono: string | null;
  estado: EstadoGeneral;
}

export interface Viaje {
  id_viaje: number;
  id_ruta: number;
  origen: string;
  destino: string;
  fecha_hora_salida: string;
  fecha_hora_llegada: string;
  precio_pasaje: string;
  estado: EstadoViaje;
  id_bus: number;
  placa_bus: string;
  capacidad_bus: number;
  id_conductor: number;
  nombre_conductor: string;
  sillas_disponibles: number;
}

export interface SillaMapa {
  id_silla: number;
  numero: string;
  ubicacion: string | null;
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
