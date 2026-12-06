import { useEffect, useRef, useState } from "react";

import { api } from "../lib/api";
import type { GoogleChallenge, TokenResponse } from "../lib/types";

const GIS_URL = "https://accounts.google.com/gsi/client";
const GIS_LOAD_TIMEOUT_MS = 12_000;

type GoogleIdentity = {
  initialize: (options: GoogleChallenge & {
    callback: (result: { credential?: string }) => void;
  }) => void;
  renderButton: (container: HTMLElement, options: {
    type: "standard"; locale: "es"; logo_alignment: "left"; text: "signin_with";
  }) => void;
};

function googleIdentity() {
  return (window as Window & {
    google?: { accounts?: { id?: GoogleIdentity } };
  }).google?.accounts?.id;
}

let loadingScript: Promise<GoogleIdentity> | undefined;

function loadGoogleIdentity(): Promise<GoogleIdentity> {
  const identity = googleIdentity();
  if (identity) return Promise.resolve(identity);
  if (loadingScript) return loadingScript;

  loadingScript = new Promise<GoogleIdentity>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = GIS_URL;
    script.async = true;

    const finish = (loaded?: GoogleIdentity) => {
      window.clearTimeout(timer);
      script.onload = null;
      script.onerror = null;
      if (loaded) {
        resolve(loaded);
      } else {
        script.remove();
        reject(new Error("Google Identity Services no está disponible"));
      }
    };
    const timer = window.setTimeout(() => finish(), GIS_LOAD_TIMEOUT_MS);
    script.onload = () => finish(googleIdentity());
    script.onerror = () => finish();
    document.head.appendChild(script);
  }).finally(() => { loadingScript = undefined; });

  return loadingScript;
}

type Status = "hidden" | "not-configured" | "ready" | "pending" | "unavailable" | "rejected";

export function GoogleSignIn({ onSuccess }: { onSuccess: (data: TokenResponse) => void }) {
  const button = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<Status>("hidden");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const container = button.current;
    if (!container) return;
    const controller = new AbortController();
    const { signal } = controller;
    let submitted = false;

    async function exchange({ credential }: { credential?: string }) {
      if (signal.aborted || submitted) return;
      submitted = true;
      if (!credential) {
        setStatus("rejected");
        return;
      }
      setStatus("pending");
      try {
        const session = await api.googleLogin(credential, signal);
        if (!signal.aborted) onSuccess(session);
      } catch {
        if (!signal.aborted) setStatus("rejected");
      }
    }

    async function setup(target: HTMLDivElement) {
      // Strict Mode cleans up its first effect before requesting a nonce/cookie.
      await Promise.resolve();
      if (signal.aborted) return;
      try {
        const challenge = await api.googleChallenge(signal);
        if (signal.aborted) return;
        if (!challenge) {
          setStatus("not-configured");
          return;
        }
        const google = await loadGoogleIdentity();
        if (signal.aborted) return;
        google.initialize({ client_id: challenge.client_id, nonce: challenge.nonce, callback: exchange });
        google.renderButton(target, {
          type: "standard", locale: "es", logo_alignment: "left", text: "signin_with",
        });
        setStatus("ready");
      } catch {
        if (!signal.aborted) setStatus("unavailable");
      }
    }

    void setup(container);
    return () => {
      controller.abort();
      container.replaceChildren();
    };
  }, [attempt, onSuccess]);

  return (
    <div className="mt-5 flex flex-col items-center gap-2 text-center text-sm text-slate-600">
      <div ref={button} hidden={status !== "hidden" && status !== "ready"} />
      {status !== "ready" && (
        <button
          type="button"
          disabled
          className="inline-flex min-h-10 max-w-full cursor-not-allowed items-center justify-center gap-2.5 rounded border border-[#747775] bg-white px-3 py-2 text-sm font-medium text-[#1f1f1f]"
        >
          <img src="/images/google-g.png" alt="" width={18} height={18} className="size-[18px] shrink-0 object-contain" />
          Iniciar sesión con Google
        </button>
      )}
      {status === "not-configured" && (
        <p role="status">Google no está configurado en este entorno. Puedes ingresar con tu correo y contraseña.</p>
      )}
      {status === "pending" && <p role="status">Ingresando con Google…</p>}
      {status === "unavailable" && (
        <p role="alert">El inicio de sesión con Google no está disponible. Puedes ingresar con tu correo y contraseña.</p>
      )}
      {status === "rejected" && (
        <>
          <p role="alert">No fue posible iniciar sesión con Google. Puedes reintentar o usar tu correo y contraseña.</p>
          <button
            type="button"
            className="mt-2 font-semibold text-navy-900 hover:text-brand-dark"
            onClick={() => {
              setStatus("hidden");
              setAttempt((current) => current + 1);
            }}
          >
            Reintentar con Google
          </button>
        </>
      )}
    </div>
  );
}
