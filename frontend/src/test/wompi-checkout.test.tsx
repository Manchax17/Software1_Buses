import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { api } from "../lib/api";
import { widgetCheckoutOptions, widgetRedirectUrl, widgetResultPath } from "../pages/PurchasePage";
import { AuthProvider } from "../lib/auth";
import type { Usuario, WompiEstado, WompiInicio } from "../lib/types";

const WIDGET_SRC = "https://checkout.wompi.co/widget.js";
const SESSION_TOKEN = "sesion-de-prueba";
const usuario: Usuario = {
  id_usuario: 7,
  nombre: "Ana Prueba",
  correo: "ana@example.com",
  rol: "CLIENTE",
  estado: "ACTIVO",
};

const now = Date.now();
const detalle = {
  id_viaje: 11,
  id_ruta: 4,
  origen: "Pamplona",
  destino: "Cúcuta",
  fecha_hora_salida: new Date(now + 86_400_000).toISOString(),
  fecha_hora_llegada: new Date(now + 90_000_000).toISOString(),
  estado: "PROGRAMADO",
  id_bus: 3,
  placa_bus: "ABC-123",
  capacidad_bus: 10,
  id_conductor: 2,
  nombre_conductor: "Carlos Martínez",
  tarifa_base: "40000.00",
  sillas_disponibles: 4,
  sillas: [
    { id_silla: 1, numero: "01", estado: "LIBRE" },
    { id_silla: 2, numero: "02", estado: "LIBRE" },
  ],
};

const compra = {
  id_compra: 55,
  id_usuario: 7,
  fecha_hora: new Date(now).toISOString(),
  total: "40000.00",
  estado: "PENDIENTE_PAGO",
  id_viaje: 11,
  pasajeros: [{ id_pasajero: 1, nombre: "Ana Prueba", documento: "12345678" }],
  reservas: [
    {
      id_reserva: 1,
      id_viaje: 11,
      id_silla: 1,
      numero_silla: "01",
      estado: "ACTIVA",
      fecha_hora_expiracion: new Date(now + 600_000).toISOString(),
    },
  ],
};

const inicio: WompiInicio = {
  id_compra: 55,
  referencia: "REF-55",
  monto_centavos: 4_000_000,
  moneda: "COP",
  llave_publica: "pub_test_prueba",
  firma_integridad: "firma-integridad-de-prueba",
  entorno: "sandbox",
};

const estadoPendiente: WompiEstado = {
  id_compra: 55,
  referencia: "REF-55",
  estado_financiero: "PENDIENTE",
  estado_operativo: "PENDIENTE",
  mensaje: "Estamos esperando la confirmación de Wompi.",
  tickets: [],
};
const estadoEmitido: WompiEstado = {
  ...estadoPendiente,
  estado_financiero: "APROBADO",
  estado_operativo: "EMITIDO",
  mensaje: "Pago aprobado. Tus tiquetes fueron emitidos.",
  tickets: [
    { codigo_tiquete: "TK-55-01", id_silla: 1, estado: "VENDIDO" },
    { codigo_tiquete: "TK-55-02", id_silla: 2, estado: "VENDIDO" },
  ],
};
const estadoRevision: WompiEstado = {
  ...estadoPendiente,
  estado_financiero: "APROBADO",
  estado_operativo: "REVISION_MANUAL",
  mensaje: "Tu pago fue aprobado, pero los tiquetes no se emitieron. Un asesor revisará tu compra.",
};

type WidgetOptions = {
  currency: string;
  amountInCents: number;
  reference: string;
  publicKey: string;
  signature: { integrity: string };
  redirectUrl?: string;
};

type WidgetResult = { transaction: { id: string; status: string } };

let estadoResponses: WompiEstado[] = [];
let created: WidgetOptions[] = [];
let checkoutOpen = vi.fn();
let widgetCallback: ((result: WidgetResult) => void) | null = null;
let widgetConstructor = vi.fn();

const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function pathOf(url: string) {
  return new URL(url, "http://localhost").pathname;
}

function callsTo(path: string) {
  return fetchMock.mock.calls.filter(([url]) => pathOf(url) === path);
}

function widgetScripts() {
  return Array.from(document.querySelectorAll<HTMLScriptElement>("script[data-wompi-widget]"));
}

// El SDK real exige un callback en open(): si falta, widgetCallbackSet(undefined)
// lanza una cadena («Wompi Widget Error: …»), no un Error. El doble reproduce
// ese contrato para que una regresión vuelva a fallar aquí.
function installWidget(failure?: unknown) {
  created = [];
  widgetCallback = null;
  checkoutOpen = vi.fn();
  widgetConstructor = vi.fn(function (this: unknown, options: WidgetOptions) {
    created.push(options);
    return {
      open: (callback?: (result: WidgetResult) => void) => {
        if (failure !== undefined) throw failure;
        if (typeof callback !== "function") {
          throw "Wompi Widget Error:\nDebes especificar una función de respuesta";
        }
        widgetCallback = callback;
        checkoutOpen(callback);
      },
    };
  });
  (window as unknown as { WidgetCheckout?: unknown }).WidgetCheckout = widgetConstructor;
}

async function waitForWidgetScript() {
  return waitFor(() => {
    const script = widgetScripts()[0];
    if (!script) throw new Error("El widget de Wompi no se inyectó");
    return script;
  });
}

async function fireScriptLoad(script: HTMLScriptElement) {
  await act(async () => {
    script.dispatchEvent(new Event("load"));
  });
}

function renderRoute(path: string, authenticated = true) {
  if (authenticated) {
    localStorage.setItem("transporte_token", SESSION_TOKEN);
    localStorage.setItem("transporte_usuario", JSON.stringify(usuario));
  }
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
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

async function startCheckout(expectWompi = true) {
  renderRoute("/compra?id_viaje=11&sillas=1");
  fireEvent.change(await screen.findByLabelText(/Nombre completo/i), {
    target: { value: "Ana Prueba" },
  });
  fireEvent.change(screen.getByLabelText(/Documento de identidad/i), {
    target: { value: "12345678" },
  });
  fireEvent.click(screen.getByRole("button", { name: /Reservar sillas y continuar/i }));
  if (expectWompi) {
    await screen.findByText("Ambiente de pruebas (Sandbox). No se realizan cobros reales.");
    return;
  }
  await screen.findByRole("heading", { name: "Método de pago" });
}

beforeEach(() => {
  vi.stubEnv("VITE_WOMPI_ENABLED", "true");
  vi.stubEnv("VITE_API_URL", "/api");
  estadoResponses = [];
  created = [];
  checkoutOpen = vi.fn();
  widgetCallback = null;
  widgetConstructor = vi.fn();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (url) => {
    switch (pathOf(url)) {
      case "/api/usuarios/yo":
        return json(JSON.parse(localStorage.getItem("transporte_usuario") ?? "null") ?? usuario);
      case "/api/viajes/11":
        return json(detalle);
      case "/api/compras/pendiente":
        // El contrato real devuelve null cuando no hay compra activa; sin esta
        // respuesta válida la consulta compartida quedaría en error.
        return json(null);
      case "/api/compras":
        return json(compra, 201);
      case "/api/pagos/wompi/iniciar":
        return json(inicio, 201);
      case "/api/pagos/wompi/estado/55":
        return json(
          estadoResponses.length > 1
            ? estadoResponses.shift()
            : estadoResponses[0] ?? estadoPendiente,
        );
      default:
        return json([]);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  widgetScripts().forEach((node) => node.remove());
  delete (window as unknown as { WidgetCheckout?: unknown }).WidgetCheckout;
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.useRealTimers();
  vi.restoreAllMocks();
  localStorage.clear();
});

describe("compra con Wompi", () => {
  it("no muestra campos de tarjeta ni PSE en el modo Wompi", async () => {
    await startCheckout();

    expect(screen.queryByLabelText(/token de tarjeta/i)).toBeNull();
    expect(screen.queryByLabelText(/últimos 4/i)).toBeNull();
    expect(screen.queryByLabelText(/franquicia/i)).toBeNull();
    expect(screen.queryByLabelText(/banco/i)).toBeNull();
    expect(screen.queryByLabelText(/referencia pse/i)).toBeNull();
    expect(document.querySelectorAll("input, select, textarea")).toHaveLength(0);

    const paymentButtons = screen.getAllByRole("button", { name: /pagar|confirmar/i });
    expect(paymentButtons).toHaveLength(1);
    expect(paymentButtons[0]).toHaveAccessibleName(/Pagar con Wompi/i);
    expect(screen.queryByRole("button", { name: /Confirmar pago simulado/i })).toBeNull();
  });

  it("carga el script del widget una sola vez y abre el checkout con la firma del servidor", async () => {
    await startCheckout();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));

    const script = await waitForWidgetScript();
    expect(script.src).toBe(WIDGET_SRC);

    installWidget();
    await fireScriptLoad(script);

    await waitFor(() => expect(checkoutOpen).toHaveBeenCalledTimes(1));
    expect(widgetConstructor).toHaveBeenCalledTimes(1);
    expect(widgetScripts()).toHaveLength(1);
    expect(created[0]).toEqual({
      currency: "COP",
      amountInCents: 4_000_000,
      reference: "REF-55",
      publicKey: "pub_test_prueba",
      signature: { integrity: "firma-integridad-de-prueba" },
    });
    // En localhost la URL de redirección provoca un 403 de CloudFront, así que
    // la clave debe omitirse por completo, no enviarse vacía ni undefined.
    expect("redirectUrl" in created[0]).toBe(false);
    expect(callsTo("/api/pagos/wompi/iniciar")).toHaveLength(1);
    expect(typeof widgetCallback).toBe("function");
  });

  it("navega a la página de resultados desde el callback sin confirmar la compra", async () => {
    await startCheckout();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));

    const script = await waitForWidgetScript();
    installWidget();
    await fireScriptLoad(script);

    await waitFor(() => expect(checkoutOpen).toHaveBeenCalledTimes(1));
    expect(typeof widgetCallback).toBe("function");

    const mutaciones = () =>
      fetchMock.mock.calls.filter(([, init]) => (init?.method ?? "GET") !== "GET");
    const mutacionesAntes = mutaciones().length;

    await act(async () => {
      widgetCallback!({ transaction: { id: "01-123", status: "APPROVED" } });
    });

    // Sin redirectUrl, el callback solo navega: la página de resultados vuelve
    // a consultar al backend, que sigue siendo la autoridad financiera.
    expect(await screen.findByText(estadoPendiente.mensaje)).toBeInTheDocument();
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(1);
    expect(mutaciones()).toHaveLength(mutacionesAntes);
    expect(screen.queryByText(/Tiquetes emitidos/i)).toBeNull();
    expect(screen.queryByRole("link", { name: /Ver mis tiquetes/i })).toBeNull();
  });

  it("diagnostica el error real del SDK sin exponer claves ni firmas", async () => {
    await startCheckout();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));

    const script = await waitForWidgetScript();
    installWidget(
      "Wompi Widget Error:\nNo se pudo iniciar el pago para pub_test_LLAVE_FILTRADA " +
        "con firma 37c8407747e595535433ef8f6a811d853cd943046624a0ec04662b17bbf33bf5 " +
        "y test_integrity_SECRETO_FILTRADO",
    );
    await fireScriptLoad(script);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/No se pudo abrir la pasarela de pagos de Wompi/i);
    expect(alert).toHaveTextContent(/No se pudo iniciar el pago para/i);
    // Ni el token completo ni el fragmento posterior al primer guion bajo.
    expect(alert).not.toHaveTextContent(/FILTRAD/i);
    expect(alert).not.toHaveTextContent(/pub_test_/);
    expect(alert).not.toHaveTextContent(/test_integrity_/);
    expect(alert).not.toHaveTextContent(/37c8407747e595535433ef8f6a811d853cd943046624a0ec04662b17bbf33bf5/);
    expect(alert).toHaveTextContent(/\[redactado\]/);
    expect(screen.getByRole("button", { name: /Pagar con Wompi/i })).toBeEnabled();
  });

  it("envía una sola solicitud de inicio ante un doble clic", async () => {
    await startCheckout();
    const payButton = screen.getByRole("button", { name: /Pagar con Wompi/i });

    await act(async () => {
      payButton.click();
      payButton.click();
    });

    await waitFor(() => expect(callsTo("/api/pagos/wompi/iniciar")).toHaveLength(1));
    expect(widgetScripts()).toHaveLength(1);

    const script = await waitForWidgetScript();
    installWidget();
    await fireScriptLoad(script);
    await waitFor(() => expect(checkoutOpen).toHaveBeenCalledTimes(1));
    expect(widgetConstructor).toHaveBeenCalledTimes(1);
    expect(callsTo("/api/pagos/wompi/iniciar")).toHaveLength(1);
  });

  it("muestra un mensaje reintentable cuando el script del widget no carga", async () => {
    await startCheckout();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));

    const script = await waitForWidgetScript();
    await act(async () => {
      script.dispatchEvent(new Event("error"));
    });

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/No se pudo cargar la pasarela de pagos de Wompi/i);
    expect(alert).toHaveTextContent(/Vuelve a intentarlo/i);
    expect(widgetConstructor).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /Pagar con Wompi/i })).toBeEnabled();

    installWidget();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));
    await waitFor(() => expect(checkoutOpen).toHaveBeenCalledTimes(1));
    expect(widgetScripts()).toHaveLength(0);
    expect(callsTo("/api/pagos/wompi/iniciar")).toHaveLength(2);
  });

  it("no guarda la firma de integridad ni secretos en el almacenamiento ni en el DOM", async () => {
    await startCheckout();
    fireEvent.click(screen.getByRole("button", { name: /Pagar con Wompi/i }));

    const script = await waitForWidgetScript();
    installWidget();
    await fireScriptLoad(script);
    await waitFor(() => expect(checkoutOpen).toHaveBeenCalledTimes(1));

    expect(Object.keys(localStorage).sort()).toEqual(["transporte_token", "transporte_usuario"]);
    const stored = Object.values(localStorage).join(" ");
    expect(stored).not.toContain("firma-integridad-de-prueba");
    expect(document.body.innerHTML).not.toContain("firma-integridad-de-prueba");
    expect(document.body.innerHTML).not.toContain(SESSION_TOKEN);
  });

  it("conserva el pago simulado con tarjeta y PSE cuando Wompi está deshabilitado", async () => {
    vi.stubEnv("VITE_WOMPI_ENABLED", "false");
    await startCheckout(false);
    expect(
      screen.queryByText("Ambiente de pruebas (Sandbox). No se realizan cobros reales."),
    ).toBeNull();
    expect(screen.getByLabelText(/token de tarjeta/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /PSE/i }));
    expect(screen.getByLabelText(/banco/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Confirmar pago simulado/i })).toBeInTheDocument();
  });
});

describe("retorno desde la pasarela", () => {
  it("deja de consultar el estado cuando la compra se emite", async () => {
    estadoResponses = [estadoPendiente, estadoEmitido];
    renderRoute("/compra/resultado/55");

    expect(await screen.findByText(estadoPendiente.mensaje)).toBeInTheDocument();
    expect(
      await screen.findByText(estadoEmitido.mensaje, undefined, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Ver mis tiquetes/i })).toBeInTheDocument();
    expect(screen.getByText("Tiquetes emitidos: 2")).toBeInTheDocument();

    const consultas = callsTo("/api/pagos/wompi/estado/55");
    expect(consultas).toHaveLength(2);
    expect(consultas[0][1]).toEqual(
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: `Bearer ${SESSION_TOKEN}` }),
      }),
    );

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 900));
    });
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(2);
  });

  it("muestra el mensaje de revisión manual y no confirma la compra", async () => {
    estadoResponses = [estadoRevision];
    renderRoute("/compra/resultado/55");

    expect(await screen.findByText(estadoRevision.mensaje)).toBeInTheDocument();
    expect(screen.queryByText(/Pago aprobado y tiquetes emitidos/i)).toBeNull();
    expect(screen.queryByText(/Tiquetes emitidos/i)).toBeNull();
    expect(screen.queryByRole("link", { name: /Ver mis tiquetes/i })).toBeNull();
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(1);
  });

  it("no confirma el pago solo por volver del navegador", async () => {
    estadoResponses = [estadoPendiente];
    renderRoute("/compra/resultado/55?id=transaccion-externa");

    expect(await screen.findByText(estadoPendiente.mensaje)).toBeInTheDocument();
    expect(screen.queryByText(/Pago aprobado/i)).toBeNull();
    expect(screen.queryByRole("link", { name: /Ver mis tiquetes/i })).toBeNull();
  });

  it("recupera el estado tras recargar la página con la sesión guardada", async () => {
    estadoResponses = [estadoEmitido];
    renderRoute("/compra/resultado/55");

    expect(await screen.findByText(estadoEmitido.mensaje)).toBeInTheDocument();
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(1);
  });

  it("envía a iniciar sesión cuando no hay sesión y no consulta el estado", async () => {
    renderRoute("/compra/resultado/55", false);

    expect(
      await screen.findByRole("heading", { name: "Bienvenido de nuevo" }),
    ).toBeInTheDocument();
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(0);
  });

  it("explica que falta el identificador cuando la ruta no lo trae", async () => {
    renderRoute("/compra/resultado");

    expect(
      await screen.findByText(/No encontramos el identificador de la compra/i),
    ).toBeInTheDocument();
    expect(callsTo("/api/pagos/wompi/estado/55")).toHaveLength(0);
  });

  it("detiene la consulta cuando se agota el tiempo máximo y permite reintentar", async () => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"],
    });
    vi.spyOn(api, "me").mockResolvedValue(usuario);
    const estadoSpy = vi.spyOn(api, "getEstadoPagoWompi").mockResolvedValue(estadoPendiente);
    renderRoute("/compra/resultado/55");

    // Avanzar en tramos deja correr las microtareas de cada sondeo encadenado.
    for (let elapsed = 0; elapsed < 40_000; elapsed += 1000) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
    }

    expect(screen.getByRole("button", { name: /Volver a consultar/i })).toBeInTheDocument();
    const consultas = estadoSpy.mock.calls.length;
    expect(consultas).toBeGreaterThan(1);

    for (let elapsed = 0; elapsed < 10_000; elapsed += 1000) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
    }
    expect(estadoSpy.mock.calls).toHaveLength(consultas);
  });
});

describe("redirectUrl del widget según el origen", () => {
  const compra = { id_compra: 55 };
  const redirectUrlEn = (origin: string, protocol: string, hostname: string) =>
    widgetRedirectUrl(compra, { origin, protocol, hostname });

  it("omite redirectUrl en localhost y en direcciones loopback", () => {
    expect(redirectUrlEn("http://localhost:5173", "http:", "localhost")).toBeUndefined();
    expect(redirectUrlEn("https://localhost", "https:", "localhost")).toBeUndefined();
    expect(redirectUrlEn("https://portal.localhost", "https:", "portal.localhost")).toBeUndefined();
    expect(redirectUrlEn("http://127.0.0.1:5173", "http:", "127.0.0.1")).toBeUndefined();
    expect(redirectUrlEn("http://127.8.9.10", "http:", "127.8.9.10")).toBeUndefined();
    expect(redirectUrlEn("https://127.0.0.1", "https:", "127.0.0.1")).toBeUndefined();
    expect(redirectUrlEn("http://[::1]:5173", "http:", "[::1]")).toBeUndefined();
    expect(redirectUrlEn("https://[::1]", "https:", "[::1]")).toBeUndefined();
  });

  it("incluye redirectUrl en las opciones solo cuando Wompi puede redirigir", () => {
    const publica = "https://portal.example.com/compra/resultado/55";
    expect(widgetCheckoutOptions(inicio, publica)).toEqual({
      currency: "COP",
      amountInCents: 4_000_000,
      reference: "REF-55",
      publicKey: "pub_test_prueba",
      signature: { integrity: "firma-integridad-de-prueba" },
      redirectUrl: publica,
    });
    expect("redirectUrl" in widgetCheckoutOptions(inicio, undefined)).toBe(false);
  });

  it("mantiene redirectUrl en un despliegue HTTPS público", () => {
    expect(redirectUrlEn("https://portal.example.com", "https:", "portal.example.com")).toBe(
      "https://portal.example.com/compra/resultado/55",
    );
  });

  it("omite redirectUrl en un origen público sin HTTPS", () => {
    expect(redirectUrlEn("http://192.168.1.10:5173", "http:", "192.168.1.10")).toBeUndefined();
    expect(redirectUrlEn("http://portal.example.com", "http:", "portal.example.com")).toBeUndefined();
  });

  it("solo navega desde el callback cuando Wompi no redirige", () => {
    expect(widgetResultPath(compra, "https://portal.example.com/compra/resultado/55")).toBeNull();
    expect(widgetResultPath(compra, undefined)).toBe("/compra/resultado/55");
  });
});
