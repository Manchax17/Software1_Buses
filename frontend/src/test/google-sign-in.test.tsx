import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "../lib/auth";
import { LoginPage } from "../pages/LoginPage";

const challengePath = "/api/usuarios/google/desafio";
const googleLoginPath = "/api/usuarios/google/ingresar";
const passwordLoginPath = "/api/usuarios/ingresar";
const gisUrl = "https://accounts.google.com/gsi/client";
const challenge = { client_id: "public-test.apps.googleusercontent.com", nonce: "nonce-de-prueba" };
const credential = "credencial-google-ficticia";
const usuario = {
  id_usuario: 7, nombre: "Ana Prueba", correo: "ana@example.com", rol: "CLIENTE", estado: "ACTIVO",
};
const session = { access_token: "sesion-de-prueba", token_type: "bearer", usuario };
const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function CurrentRoute() {
  const { pathname, search } = useLocation();
  const { user } = useAuth();
  return <h1>{pathname}{search} · {user?.nombre}</h1>;
}

function renderLogin(from?: unknown) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[{ pathname: "/ingresar", state: { from } }]}>
          <AuthProvider>
            <Routes>
              <Route path="/ingresar" element={<LoginPage />} />
              <Route path="*" element={<CurrentRoute />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    </StrictMode>,
  );
}

function gisScript() {
  return document.querySelector<HTMLScriptElement>(`script[src="${gisUrl}"]`);
}

async function loadGisStub() {
  await waitFor(() => expect(gisScript()).toBeInTheDocument());
  type GoogleOptions = {
    client_id: string;
    nonce: string;
    callback: (result: { credential: string }) => void;
  };
  let onCredential: GoogleOptions["callback"];
  const initialize = vi.fn((options: GoogleOptions) => { onCredential = options.callback; });
  const renderButton = vi.fn((container: HTMLElement) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Iniciar sesión con Google";
    button.onclick = () => onCredential({ credential });
    container.append(button);
  });
  const prompt = vi.fn();
  vi.stubGlobal("google", { accounts: { id: { initialize, renderButton, prompt } } });
  fireEvent.load(gisScript()!);
  return { initialize, renderButton, prompt };
}

function expectNoSession() {
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
}

beforeEach(() => {
  fetchMock.mockReset().mockImplementation(async (url) => {
    switch (url) {
      case challengePath: return response(challenge);
      case googleLoginPath:
      case passwordLoginPath: return response(session);
      case "/api/usuarios/yo": return response(usuario);
      default: throw new Error(`Solicitud no simulada: ${url}`);
    }
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  const script = gisScript();
  if (script) {
    fireEvent.error(script);
    script.remove();
  }
  localStorage.clear();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

function activeGoogleButton() {
  return waitFor(() => {
    const button = screen.getByRole("button", { name: "Iniciar sesión con Google" });
    expect(button).toBeEnabled();
    return button;
  });
}

it("carga el botón oficial solo después del desafío y usa la sesión de la aplicación", async () => {
  let resolveChallenge!: (value: Response) => void;
  const pending = new Promise<Response>((resolve) => { resolveChallenge = resolve; });
  fetchMock.mockImplementationOnce(() => pending);
  renderLogin("/compra?id_viaje=1");
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  expect(fetchMock).toHaveBeenCalledWith(challengePath, expect.objectContaining({
    method: "GET", credentials: "same-origin", mode: "same-origin", cache: "no-store",
  }));
  expect(gisScript()).not.toBeInTheDocument();
  const placeholder = screen.getByRole("button", { name: "Iniciar sesión con Google" });
  expect(placeholder).toBeVisible();
  expect(placeholder).toBeDisabled();
  expect(placeholder.querySelector("img")).toHaveAttribute("src", "/images/google-g.png");
  expectNoSession();
  resolveChallenge(response(challenge));

  const gis = await loadGisStub();
  const googleButton = await activeGoogleButton();
  expect(gis.initialize).toHaveBeenCalledExactlyOnceWith({ ...challenge, callback: expect.any(Function) });
  expect(gis.renderButton).toHaveBeenCalledExactlyOnceWith(googleButton.parentElement, {
    type: "standard", locale: "es", logo_alignment: "left", text: "signin_with",
  });
  expect(gis.prompt).not.toHaveBeenCalled();
  expect(googleButton).toBeEnabled();
  expect(placeholder).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  fireEvent.click(googleButton);

  expect(await screen.findByRole("heading", { name: "/compra?id_viaje=1 · Ana Prueba" })).toBeVisible();
  expect(fetchMock).toHaveBeenCalledWith(googleLoginPath, expect.objectContaining({
    method: "POST", credentials: "same-origin", mode: "same-origin", redirect: "error",
    body: JSON.stringify({ credential }),
  }));
  expect(localStorage.getItem("transporte_token")).toBe(session.access_token);
  expect(JSON.parse(localStorage.getItem("transporte_usuario")!)).toEqual(usuario);
  expect(localStorage.length).toBe(2);
  expect(sessionStorage.length).toBe(0);
  expect(JSON.stringify(Object.entries(localStorage))).not.toContain(credential);
});

it.each(["//otro.example/", "/\\otro.example/", "https://otro.example/", { pathname: "/no" }])(
  "usa el inicio como destino para un retorno no local: %j",
  async (from) => {
    renderLogin(from);
    await loadGisStub();
    fireEvent.click(await activeGoogleButton());
    expect(await screen.findByRole("heading", { name: "/ · Ana Prueba" })).toBeVisible();
    expect(localStorage.getItem("transporte_token")).toBe(session.access_token);
  },
);

it("mantiene el ingreso por correo y contraseña cuando Google está desactivado (503)", async () => {
  fetchMock.mockResolvedValueOnce(response({ detail: "No configurado" }, 503));
  renderLogin("/mis-tiquetes?pagina=2");
  expect(await screen.findByRole("status")).toHaveTextContent("Google no está configurado en este entorno. Puedes ingresar con tu correo y contraseña.");
  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(challengePath, expect.objectContaining({ method: "GET" }));
  expect(gisScript()).not.toBeInTheDocument();
  const googleButton = screen.getByRole("button", { name: "Iniciar sesión con Google" });
  expect(googleButton).toBeVisible();
  expect(googleButton).toBeDisabled();
  fireEvent.click(googleButton);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expectNoSession();

  const password = "Formulario123";
  fireEvent.change(screen.getByLabelText("Correo electrónico"), { target: { value: usuario.correo } });
  fireEvent.change(screen.getByLabelText("Contraseña"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Ingresar" }));
  expect(await screen.findByRole("heading", { name: "/mis-tiquetes?pagina=2 · Ana Prueba" })).toBeVisible();
  expect(fetchMock).toHaveBeenCalledWith(passwordLoginPath, expect.objectContaining({
    method: "POST", body: JSON.stringify({ correo: usuario.correo, password }),
  }));
  expect(localStorage.getItem("transporte_token")).toBe(session.access_token);
});

const unavailable = "El inicio de sesión con Google no está disponible. Puedes ingresar con tu correo y contraseña.";
const rejected = "No fue posible iniciar sesión con Google. Puedes reintentar o usar tu correo y contraseña.";

it.each([
  ["el backend devuelve un error", () => Promise.resolve(response({ detail: "Error de prueba" }, 502))],
  ["el backend no responde", () => Promise.reject(new TypeError("Sin conexión"))],
  ["el backend no entrega un client ID", () => Promise.resolve(response({ nonce: challenge.nonce }))],
  ["el backend no entrega un nonce", () => Promise.resolve(response({ client_id: challenge.client_id }))],
] as const)("no carga Google si %s", async (_, setupChallenge) => {
  fetchMock.mockImplementationOnce(setupChallenge);
  renderLogin();
  expect(await screen.findByRole("alert")).toHaveTextContent(unavailable);
  expect(gisScript()).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  expectNoSession();
});

it("mantiene disponible el formulario local si no se carga el script de Google", async () => {
  renderLogin();
  await waitFor(() => expect(gisScript()).toBeInTheDocument());
  fireEvent.error(gisScript()!);
  expect(await screen.findByRole("alert")).toHaveTextContent(unavailable);
  expect(gisScript()).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Iniciar sesión con Google" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expectNoSession();
});

it("conserva el formulario y obtiene otro nonce tras el rechazo de Google", async () => {
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation((url, init) => url === googleLoginPath
    ? Promise.resolve(response({ detail: credential }, 401)) : base(url, init));
  renderLogin();
  const correo = screen.getByLabelText("Correo electrónico");
  const password = screen.getByLabelText("Contraseña");
  fireEvent.change(correo, { target: { value: usuario.correo } });
  fireEvent.change(password, { target: { value: "Formulario123" } });
  const { initialize } = await loadGisStub();
  fireEvent.click(await activeGoogleButton());
  expect(await screen.findByRole("alert")).toHaveTextContent(rejected);
  expect(screen.getByRole("alert")).not.toHaveTextContent(credential);
  expect(correo).toHaveValue(usuario.correo);
  expect(password).toHaveValue("Formulario123");
  expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  expectNoSession();
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([challengePath, googleLoginPath]);

  const freshChallenge = { ...challenge, nonce: "otro-nonce-de-prueba" };
  fetchMock.mockResolvedValueOnce(response(freshChallenge));
  fireEvent.click(screen.getByRole("button", { name: "Reintentar con Google" }));
  expect(await activeGoogleButton()).toBeVisible();
  expect(initialize).toHaveBeenLastCalledWith({ ...freshChallenge, callback: expect.any(Function) });
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([challengePath, googleLoginPath, challengePath]);
  expectNoSession();
});
