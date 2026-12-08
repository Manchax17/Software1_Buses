import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, getStoredToken } from "./api";
import type { CompraPendiente } from "./types";

// Clave única de la compra activa del usuario en la caché de react-query.
// Vive aquí para que cabecera, Mis tiquetes, detalle de viaje y checkout
// compartan una sola consulta; `PendingPurchaseNotice` la reexporta.
export const PENDING_PURCHASE_KEY = ["compra", "pendiente"] as const;

// Claves de sesión ya existentes: no se añade ningún almacenamiento nuevo.
const TOKEN_KEY = "transporte_token";
const USER_KEY = "transporte_usuario";
const SESSION_KEYS: readonly string[] = [TOKEN_KEY, USER_KEY];

// D2: refresco moderado y sólo mientras hay compra; nunca cada segundo.
const INTERVALO_SONDEO = 30_000;
const FRESCURA = 15_000;

export const AVISO_COMPRA_FINALIZADA =
  "Tu compra pendiente ya no está activa: puede haber vencido, haberse pagado o haberse abandonado.";

type PendingPurchaseState = {
  compra: CompraPendiente | null;
  isLoading: boolean;
  error: Error | null;
  refetch: ReturnType<typeof useQuery<CompraPendiente | null>>["refetch"];
  esSesionExpirada: boolean;
  limpiar: () => void;
  // Aviso de transición (S8): la compra dejó de estar activa mientras se
  // consultaba, por ejemplo porque venció o se pagó en otra pestaña.
  aviso: string | null;
};

// Firma de la sesión guardada: cualquier cambio de token o de usuario invalida
// la compra cacheada del usuario anterior (D4).
function firmaSesion(): string {
  return `${localStorage.getItem(TOKEN_KEY) ?? ""}\u0000${localStorage.getItem(USER_KEY) ?? ""}`;
}

// D3/D4: sincronización entre pestañas y limpieza al cerrar sesión o cambiar de
// usuario. Se monta también desde la cabecera compartida porque el indicador se
// desmonta justamente cuando la sesión termina.
export function usePendingPurchaseSessionSync(): void {
  const queryClient = useQueryClient();
  const firma = firmaSesion();
  const firmaPrevia = useRef(firma);

  const limpiar = useCallback(() => {
    queryClient.removeQueries({ queryKey: PENDING_PURCHASE_KEY });
  }, [queryClient]);

  useEffect(() => {
    if (firmaPrevia.current === firma) return;
    firmaPrevia.current = firma;
    limpiar();
  }, [firma, limpiar]);

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key !== null && !SESSION_KEYS.includes(event.key)) return;
      limpiar();
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [limpiar]);
}

export function usePendingPurchase(): PendingPurchaseState {
  const queryClient = useQueryClient();
  usePendingPurchaseSessionSync();

  const conToken = Boolean(getStoredToken());
  const firma = firmaSesion();
  const firmaPrevia = useRef(firma);
  const anterior = useRef<CompraPendiente | null | undefined>(undefined);
  const [aviso, setAviso] = useState<string | null>(null);

  const limpiar = useCallback(() => {
    queryClient.removeQueries({ queryKey: PENDING_PURCHASE_KEY });
    anterior.current = undefined;
    setAviso(null);
  }, [queryClient]);

  useEffect(() => {
    if (firmaPrevia.current === firma) return;
    firmaPrevia.current = firma;
    limpiar();
  }, [firma, limpiar]);

  const query = useQuery<CompraPendiente | null>({
    queryKey: PENDING_PURCHASE_KEY,
    queryFn: api.getCompraPendiente,
    // Sin sesión no puede existir una compra propia: no se consulta.
    enabled: conToken,
    staleTime: FRESCURA,
    // El cliente global desactiva el refresco al recuperar el foco (D2).
    refetchOnWindowFocus: true,
    // Sólo se sondea mientras el backend confirma una compra activa.
    refetchInterval: (consulta) =>
      consulta.state.data ? INTERVALO_SONDEO : false,
  });

  const { isSuccess, data } = query;
  useEffect(() => {
    if (!isSuccess) return;
    const actual = data ?? null;
    const previo = anterior.current;
    anterior.current = actual;
    if (previo && !actual) {
      setAviso(AVISO_COMPRA_FINALIZADA);
      return;
    }
    if (actual) setAviso(null);
  }, [isSuccess, data]);

  return {
    compra: query.data ?? null,
    isLoading: conToken && query.isPending,
    // D5: un error nunca se convierte en "no hay compra pendiente".
    error: query.error,
    refetch: query.refetch,
    esSesionExpirada:
      query.error instanceof ApiError &&
      (query.error.status === 401 || query.error.status === 403),
    limpiar,
    aviso,
  };
}
