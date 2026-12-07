import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { App } from "../App";
import { AuthProvider } from "../lib/auth";

const linkToken = "prueba+reset/=&%2F#";
const fragment = `#token=${encodeURIComponent(linkToken)}`;
const password = "contraseña-nueva";
const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>();

function NavigationProbe() {
  const { pathname, search, hash, state } = useLocation();
  const action = useNavigationType();
  const navigate = useNavigate();
  return (
    <>
      <output data-testid="location">{pathname + search + hash}</output>
      <output data-testid="navigation">{action}</output>
      <output data-testid="location-state">{JSON.stringify(state)}</output>
      <button onClick={() => navigate(-1)}>Atrás del navegador</button>
      <button onClick={() => navigate(1)}>Adelante del navegador</button>
      <button onClick={() => navigate(`/recuperar${fragment}`)}>Abrir enlace de prueba</button>
      <button onClick={() => navigate("/recuperar")}>Ir a recuperación</button>
    </>
  );
}

function renderRecovery(...entries: string[]) {
  const queryClient = new QueryClient();
  return render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={entries}>
          <NavigationProbe />
          <AuthProvider><App /></AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>
    </StrictMode>,
  );
}

function submitNewPassword() {
  fireEvent.change(screen.getByLabelText("Nueva contraseña"), { target: { value: password } });
  fireEvent.change(screen.getByLabelText("Confirmar contraseña"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Cambiar contraseña" }));
}

function expectPost(endpoint: string, body: object) {
  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(`/api/usuarios/${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});

it("aplica no-referrer en ambos formularios de recuperación y lo retira al salir", async () => {
  const storageWrites = vi.spyOn(Storage.prototype, "setItem");
  const referrerPolicies = () => document.head.querySelectorAll('meta[name="referrer"]');
  const expectRecoveryPolicy = () => {
    const policies = referrerPolicies();
    expect(policies).toHaveLength(1);
    expect(policies[0]).toHaveAttribute("content", "no-referrer");
  };

  const view = renderRecovery("/registro");
  await screen.findByRole("heading", { name: "Crea tu cuenta" });
  expect(referrerPolicies()).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Ir a recuperación" }));
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  expectRecoveryPolicy();
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  expect(screen.getByRole("heading", { name: "Define una nueva contraseña" })).toBeInTheDocument();
  expectRecoveryPolicy();
  fireEvent.click(screen.getByRole("button", { name: "Volver a solicitar un token" }));
  expectRecoveryPolicy();

  expect(fetchMock).not.toHaveBeenCalled();
  let policiesAtLoginRequest: number | undefined;
  fetchMock.mockImplementationOnce(async () => {
    policiesAtLoginRequest = referrerPolicies().length;
    return new Response(null, { status: 503 });
  });
  fireEvent.click(screen.getByRole("link", { name: "Volver a iniciar sesión" }));
  expect(await screen.findByText("Google no está configurado en este entorno. Puedes ingresar con tu correo y contraseña.")).toHaveAttribute("role", "status");
  expect(fetchMock).toHaveBeenCalledExactlyOnceWith("/api/usuarios/google/desafio", {
    cache: "no-store",
    credentials: "same-origin",
    method: "GET",
    mode: "same-origin",
    redirect: "error",
    signal: expect.any(AbortSignal),
  });
  expect(policiesAtLoginRequest).toBe(0);
  expect(referrerPolicies()).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Atrás del navegador" }));
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  expectRecoveryPolicy();
  view.unmount();
  expect(referrerPolicies()).toHaveLength(0);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(storageWrites).not.toHaveBeenCalled();
  expect(localStorage).toHaveLength(0);
  expect(sessionStorage).toHaveLength(0);
});

it("abre el enlace de correo, reemplaza su historial y envía el token decodificado una vez", async () => {
  const storageWrites = vi.spyOn(Storage.prototype, "setItem");
  fetchMock.mockResolvedValueOnce(Response.json({ detail: "Contraseña actualizada" }));
  const view = renderRecovery("/registro", `/recuperar?origen=correo${fragment}`);

  await screen.findByRole("heading", { name: "Define una nueva contraseña" });
  expect(screen.queryByLabelText("Token de recuperación")).not.toBeInTheDocument();
  await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/recuperar?origen=correo"));
  expect(screen.getByTestId("navigation").textContent).toBe("REPLACE");
  expect(screen.getByTestId("location-state").textContent).toBe("null");
  expect(document.head.querySelector('meta[name="referrer"]')).toHaveAttribute("content", "no-referrer");
  expect(fetchMock).not.toHaveBeenCalled();

  submitNewPassword();
  expect(await screen.findByRole("status", { name: "Contraseña actualizada" })).toHaveTextContent(
    "Tu contraseña se actualizó. Ya puedes iniciar sesión.",
  );
  expectPost("restablecer", { token: linkToken, password });
  expect(storageWrites).not.toHaveBeenCalled();
  expect(localStorage).toHaveLength(0);
  expect(sessionStorage).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Atrás del navegador" }));
  await screen.findByRole("heading", { name: "Crea tu cuenta" });
  expect(screen.getByTestId("location").textContent).toBe("/registro");

  fireEvent.click(screen.getByRole("button", { name: "Adelante del navegador" }));
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  const cleanEntry = screen.getByTestId("location").textContent!;
  expect(cleanEntry).toBe("/recuperar?origen=correo");

  view.unmount();
  renderRecovery(cleanEntry);
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  expect(screen.getByLabelText("Token de recuperación")).toHaveValue("");
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(storageWrites).not.toHaveBeenCalled();
});

it("admite un enlace en la vista ya abierta y descarta el token al volver a solicitar", async () => {
  renderRecovery("/recuperar");
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  fireEvent.change(screen.getByLabelText("Token de recuperación"), { target: { value: "borrador-manual" } });

  fireEvent.click(screen.getByRole("button", { name: "Abrir enlace de prueba" }));
  await waitFor(() => expect(screen.getByTestId("navigation").textContent).toBe("REPLACE"));
  expect(screen.getByTestId("location").textContent).toBe("/recuperar");
  expect(screen.queryByLabelText("Token de recuperación")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Volver a solicitar un token" }));
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  expect(screen.getByLabelText("Token de recuperación")).toHaveValue("");
  expect(fetchMock).not.toHaveBeenCalled();
});

it.each([
  ["vacío", "#token=", "", "REPLACE"],
  ["mal codificado", "#token=prueba%ZZinvalida", "", "REPLACE"],
  ["duplicado", `${fragment}&token=otra-prueba`, "", "REPLACE"],
  ["en query", `?token=${encodeURIComponent(linkToken)}`, `?token=${encodeURIComponent(linkToken)}`, "POP"],
  ["fuera del formato del enlace", "#ayuda", "#ayuda", "POP"],
])("rechaza un token %s sin iniciar el restablecimiento", async (_case, suffix, cleanSuffix, action) => {
  renderRecovery(`/recuperar${suffix}`);
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  expect(screen.getByTestId("location").textContent).toBe(`/recuperar${cleanSuffix}`);
  expect(screen.getByTestId("navigation").textContent).toBe(action);
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  expect(screen.getByLabelText("Token de recuperación")).toHaveValue("");
  expect(fetchMock).not.toHaveBeenCalled();
});

it("no consume un fragmento recibido en otra ruta", async () => {
  renderRecovery(`/registro${fragment}`);
  await screen.findByRole("heading", { name: "Crea tu cuenta" });
  expect(screen.getByTestId("location").textContent).toBe(`/registro${fragment}`);
  fireEvent.click(screen.getByRole("button", { name: "Ir a recuperación" }));
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  expect(screen.getByTestId("location").textContent).toBe("/recuperar");
  expect(fetchMock).not.toHaveBeenCalled();
});

it("conserva el borrador del token manual al alternar y lo envía al restablecer", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ detail: "Contraseña actualizada" }));
  renderRecovery("/recuperar");
  fireEvent.click(await screen.findByRole("button", { name: "Ya tengo un token" }));
  fireEvent.change(screen.getByLabelText("Token de recuperación"), { target: { value: " token-manual-prueba " } });
  fireEvent.click(screen.getByRole("button", { name: "Volver a solicitar un token" }));
  fireEvent.click(screen.getByRole("button", { name: "Ya tengo un token" }));
  expect(screen.getByLabelText("Token de recuperación")).toHaveValue(" token-manual-prueba ");
  submitNewPassword();
  await screen.findByRole("heading", { name: "Recupera tu contraseña" });
  expectPost("restablecer", { token: "token-manual-prueba", password });
});

it("presenta la respuesta genérica de recuperación sin prometer el envío ni mencionar logs", async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ detail: "Si el correo existe, se generó un enlace de recuperación" }, { status: 202 }));
  renderRecovery("/recuperar");
  fireEvent.change(await screen.findByLabelText("Correo electrónico"), { target: { value: "prueba@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Solicitar token de recuperación" }));

  expect(await screen.findByText("Si podemos recuperar la cuenta asociada a ese correo, te enviaremos un enlace para restablecer tu contraseña.")).toBeInTheDocument();
  expectPost("recuperar", { correo: "prueba@example.test" });
  expect(screen.queryByText(/log del backend|envío por correo está pendiente/i)).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Volver a iniciar sesión" })).toHaveAttribute("rel", "noreferrer");
});

it.each([
  [400, "El token no es válido o ha vencido. Solicita un nuevo enlace."],
  [503, "No fue posible restablecer la contraseña. Inténtalo de nuevo."],
])("muestra un error de restablecimiento %s sin volver a exponer el token", async (status, message) => {
  fetchMock.mockResolvedValueOnce(Response.json({ detail: `Respuesta de prueba: ${linkToken}` }, { status }));
  renderRecovery(`/recuperar${fragment}`);
  await screen.findByRole("heading", { name: "Define una nueva contraseña" });
  submitNewPassword();
  expect(await screen.findByRole("alert")).toHaveTextContent(message);
  expect(screen.queryByText(/Respuesta de prueba/)).not.toBeInTheDocument();
  expect(screen.getByTestId("location").textContent).toBe("/recuperar");
  expect(screen.getByRole("button", { name: "Cambiar contraseña" })).toBeEnabled();
  expectPost("restablecer", { token: linkToken, password });
});
