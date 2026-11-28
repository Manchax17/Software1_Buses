import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";

import { App } from "../App";
import { api } from "../lib/api";
import { AuthProvider } from "../lib/auth";
import type {
  Bus,
  Ciudad,
  Conductor,
  Ruta,
  Tiquete,
  Usuario,
  Viaje,
  ViajeDetalle,
} from "../lib/types";

const viaje: Viaje = {
  id_viaje: 1,
  id_ruta: 1,
  origen: "Bucaramanga",
  destino: "Pamplona",
  fecha_hora_salida: "2026-12-01T13:00:00Z",
  fecha_hora_llegada: "2026-12-01T16:30:00Z",
  precio_pasaje: "45000.00",
  estado: "PROGRAMADO",
  id_bus: 1,
  placa_bus: "WXY-101",
  capacidad_bus: 20,
  id_conductor: 1,
  nombre_conductor: "Carlos Mendoza",
  sillas_disponibles: 19,
};

const detalle: ViajeDetalle = {
  ...viaje,
  sillas: [
    { id_silla: 1, numero: "01", ubicacion: "VENTANA", estado: "LIBRE" },
    { id_silla: 2, numero: "02", ubicacion: "PASILLO", estado: "OCUPADA" },
    { id_silla: 3, numero: "03", ubicacion: "VENTANA", estado: "RESERVADA" },
    { id_silla: 4, numero: "04", ubicacion: "PASILLO", estado: "INHABILITADA" },
  ],
};

const tiquete: Tiquete = {
  id_tiquete: 1,
  codigo_tiquete: "codigo-1",
  id_compra: 1,
  id_viaje: 1,
  id_pasajero: 1,
  nombre_pasajero: "Ana Prueba",
  documento_pasajero: "12345678",
  id_silla: 1,
  numero_silla: "01",
  precio: "45000.00",
  estado: "VENDIDO",
  emitido_en: "2026-11-27T12:00:00Z",
  origen: "Bucaramanga",
  destino: "Pamplona",
  fecha_hora_salida: "2026-12-01T13:00:00Z",
  fecha_hora_llegada: "2026-12-01T16:30:00Z",
};

const admin: Usuario = {
  id_usuario: 1,
  nombre: "Admin de Prueba",
  correo: "admin@example.com",
  telefono: null,
  rol: "ADMINISTRADOR",
  estado: "ACTIVO",
  creado_en: "2026-01-01T00:00:00Z",
};

const ciudad: Ciudad = {
  id_ciudad: 1,
  nombre: "Bucaramanga",
  departamento: "Santander",
  estado: "ACTIVO",
};

const ruta: Ruta = {
  id_ruta: 1,
  id_origen: 1,
  id_destino: 2,
  origen: "Bucaramanga",
  destino: "Pamplona",
  distancia_km: "125.00",
  duracion_estimada_min: 210,
  tarifa_base: "45000.00",
  estado: "ACTIVO",
};

const bus: Bus = {
  id_bus: 1,
  placa: "WXY-101",
  modelo: "Marcopolo",
  capacidad: 20,
  estado: "ACTIVO",
};

const conductor: Conductor = {
  id_conductor: 1,
  documento: "1090111222",
  nombre: "Carlos Mendoza",
  licencia: "C2-987654",
  telefono: null,
  estado: "ACTIVO",
};

function renderRoute(path: string, authenticated = false, isAdmin = false) {
  if (authenticated) {
    localStorage.setItem("transporte_token", "token-de-prueba");
    localStorage.setItem(
      "transporte_usuario",
      JSON.stringify(isAdmin ? admin : { ...admin, rol: "CLIENTE" }),
    );
  }

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  vi.spyOn(api, "me").mockImplementation(async () => {
    const raw = localStorage.getItem("transporte_usuario");
    return raw ? (JSON.parse(raw) as Usuario) : admin;
  });
  vi.spyOn(api, "getViajes").mockResolvedValue([viaje]);
  vi.spyOn(api, "getViaje").mockResolvedValue(detalle);
  vi.spyOn(api, "getMisTiquetes").mockResolvedValue([tiquete]);
  vi.spyOn(api, "getCotizacion").mockResolvedValue({
    id_tiquete: 1,
    fecha_hora_salida: "2026-12-01T13:00:00Z",
    fecha_hora_consulta: "2026-11-27T12:00:00Z",
    anticipacion_horas: "96.00",
    porcentaje_reembolso: "90.00",
    monto_reembolso: "40500.00",
  });
  vi.spyOn(api, "cancelarTiquete").mockResolvedValue({
    id_cancelacion: 1,
    id_tiquete: 1,
    fecha_hora: "2026-11-27T12:00:00Z",
    anticipacion_horas: "96.00",
    porcentaje_reembolso: "90.00",
    monto_reembolso: "40500.00",
    estado: "PROCESADA",
  });
  vi.spyOn(api, "adminGetViajes").mockResolvedValue([viaje]);
  vi.spyOn(api, "getCiudades").mockResolvedValue([ciudad]);
  vi.spyOn(api, "getRutas").mockResolvedValue([ruta]);
  vi.spyOn(api, "getBuses").mockResolvedValue([bus]);
  vi.spyOn(api, "getConductores").mockResolvedValue([conductor]);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("pantallas navegables", () => {
  it("carga la página de inicio con el buscador", async () => {
    renderRoute("/");
    expect(
      await screen.findByText(/Tu próximo destino empieza aquí/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Buscar viajes/i })).toBeInTheDocument();
  });

  it("carga resultados de viajes", async () => {
    renderRoute("/viajes?origen=Bucaramanga&destino=Pamplona");
    expect(
      await screen.findByRole("heading", { name: "Viajes disponibles" }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Bucaramanga → Pamplona/)).toBeInTheDocument();
  });

  it("carga el detalle del viaje y el mapa de sillas", async () => {
    renderRoute("/viajes/1");
    expect(
      await screen.findByRole("heading", { name: "Selecciona tus sillas" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Silla 01, Disponible/i)).toBeInTheDocument();
  });

  it("carga la compra autenticada", async () => {
    renderRoute("/compra?id_viaje=1", true, false);
    expect(
      await screen.findByRole("heading", { name: "Finaliza tu compra" }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Resumen de compra/i)).toBeInTheDocument();
  });

  it("carga mis tiquetes autenticado", async () => {
    renderRoute("/mis-tiquetes", true, false);
    expect(
      await screen.findByRole("heading", { name: /Mis Tiquetes/i }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Total pagado/)).toBeInTheDocument();
  });

  it("redirige a ingresar cuando no hay sesión", async () => {
    renderRoute("/mis-tiquetes");
    expect(
      await screen.findByRole("heading", { name: "Bienvenido de nuevo" }),
    ).toBeInTheDocument();
  });

  it("carga ingresar", async () => {
    renderRoute("/ingresar");
    expect(
      await screen.findByRole("heading", { name: "Bienvenido de nuevo" }),
    ).toBeInTheDocument();
  });

  it("carga registro", async () => {
    renderRoute("/registro");
    expect(
      await screen.findByRole("heading", { name: "Crea tu cuenta" }),
    ).toBeInTheDocument();
  });

  it("carga recuperación de contraseña", async () => {
    renderRoute("/recuperar");
    expect(
      await screen.findByRole("heading", { name: "Recupera tu contraseña" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Ya tengo un token/i }),
    ).toBeInTheDocument();
  });

  it("carga recursos de administración", async () => {
    renderRoute("/admin/recursos", true, true);
    expect(
      await screen.findByRole("heading", { name: "Gestión de Recursos Operativos" }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Bucaramanga/)).toBeInTheDocument();
  });

  it("carga programación de viajes", async () => {
    renderRoute("/admin/viajes", true, true);
    expect(
      await screen.findByRole("heading", { name: "Programación de Viajes" }),
    ).toBeInTheDocument();
    expect((await screen.findAllByText(/WXY-101/)).length).toBeGreaterThan(0);
  });

  it("bloquea la administración a un cliente", async () => {
    renderRoute("/admin/recursos", true, false);
    expect(
      await screen.findByRole("heading", { name: "Acceso restringido" }),
    ).toBeInTheDocument();
  });

  it("muestra 404 en una ruta desconocida", async () => {
    renderRoute("/ruta-inexistente");
    expect(
      await screen.findByRole("heading", { name: "Página no encontrada" }),
    ).toBeInTheDocument();
  });
});

describe("interacciones principales", () => {
  it("selecciona una silla y actualiza el resumen", async () => {
    renderRoute("/viajes/1");
    const seat = await screen.findByLabelText(/Silla 01, Disponible/i);
    fireEvent.click(seat);
    expect(
      await screen.findByText(/Sillas seleccionadas: 1 de 5/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Continuar al pago/i }),
    ).toBeEnabled();
  });

  it("conserva las sillas preseleccionadas en la compra", async () => {
    renderRoute("/compra?id_viaje=1&sillas=1", true, false);
    expect(
      await screen.findByRole("heading", { name: "Finaliza tu compra" }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Pasajero 1/)).toBeInTheDocument();
    expect(screen.getAllByText(/Silla 01/).length).toBeGreaterThan(0);
  });

  it("abre y cierra el diálogo de reembolso", async () => {
    renderRoute("/mis-tiquetes", true, false);
    const trigger = await screen.findByRole("button", {
      name: /Solicitar cancelación · Silla 01/i,
    });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();
    expect(await screen.findByText(/Monto a devolver/)).toBeInTheDocument();
    expect(await screen.findByText(/90.00 %/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cerrar" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });
});
