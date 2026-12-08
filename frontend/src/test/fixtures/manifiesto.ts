import type { ManifiestoOut } from "../../lib/types";

/** Exclusivamente para tests y capturas. Nunca se importa desde la aplicación. */
export const manifiestoFixture: ManifiestoOut = {
  id_viaje: 284, origen: "Pamplona", destino: "Cúcuta",
  fecha_hora_salida: "2026-12-15T13:00:00Z", fecha_hora_llegada: "2026-12-15T15:00:00Z",
  estado: "PROGRAMADO", id_bus: 3, placa_bus: "ABC-123", capacidad: 40,
  id_conductor: 2, nombre_conductor: "Carlos Martínez",
  vendidos: 28, ocupacion: 70, inconsistencia: null,
  pasajeros: Array.from({ length: 28 }, (_, i) => ({
    silla: String(i + 1).padStart(2, "0"),
    nombre: ["Ana Torres Ramírez", "Luis Pérez Gómez", "María Gómez Pineda"][i] ?? `Pasajero de prueba ${i + 1}`,
    documento: i === 0 ? "****4821" : "****1234",
    codigo_tiquete: `TEST-284-${String(i + 1).padStart(4, "0")}`,
    estado: "VENDIDO",
  })),
};
