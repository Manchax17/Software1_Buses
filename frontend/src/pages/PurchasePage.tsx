import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";

import { ErrorState, LoadingState } from "../components/Feedback";
import {
  AlertTriangleIcon,
  CheckCircleIcon,
  ClockIcon,
  SeatIcon,
} from "../components/Icons";
import {
  PendingPurchaseNotice,
  PendingPurchaseQueryError,
  formatRemainingTime,
  usePurchaseCountdown,
} from "../components/PendingPurchaseNotice";
import { SearchSummary } from "../components/SearchSummary";
import { api, ApiError, wompiConfiguracion } from "../lib/api";
import { formatDateTime } from "../lib/format";
import {
  formatTripAmount,
  MAX_SEATS,
  tripPurchaseBlock,
  unavailableSeatIds,
  useDepartureClock,
} from "../lib/tripAvailability";
import type { Compra, Pago, ViajeDetalle, WompiInicio } from "../lib/types";
import {
  PENDING_PURCHASE_KEY,
  usePendingPurchase,
} from "../lib/usePendingPurchase";

// La compra en curso se crea aquí o se recupera de GET /compras/pendiente; en
// el segundo caso el backend ya entrega fecha_hora_expiracion.
type CompraEnCurso = Compra & { fecha_hora_expiracion?: string };

// R4-003: desenlace de la recuperación explícita de la compra pendiente cuando
// el backend responde `compra_activa_existente`. Cada estado tiene una salida
// visible; ninguno abandona ni crea una compra.
type EstadoRecuperacion =
  | "inactivo"
  | "recuperando"
  | "fallo"
  | "sesion-expirada"
  | "sin-compra";

const compraSchema = z.object({
  pasajeros: z
    .array(
      z.object({
        nombre: z
          .string()
          .trim()
          .min(2, "Escriba el nombre del pasajero")
          .max(120),
        documento: z
          .string()
          .trim()
          .min(5, "El documento debe tener al menos 5 caracteres")
          .max(30),
      }),
    )
    .min(1, "Seleccione al menos una silla")
    .max(MAX_SEATS, "Máximo cinco pasajeros por compra"),
});

const cardSchema = z.object({
  token_tarjeta: z.string().trim().min(4, "Ingrese un token de prueba"),
  ultimos4: z.string().regex(/^\d{4}$/, "Deben ser 4 dígitos"),
  franquicia: z.string().trim().min(2, "Indique la franquicia"),
});

const pseSchema = z.object({
  banco: z.string().trim().min(2, "Seleccione o escriba un banco"),
  referencia_pse: z.string().trim().min(3, "Ingrese una referencia"),
});

type CompraForm = z.infer<typeof compraSchema>;
type CardForm = z.infer<typeof cardSchema>;
type PseForm = z.infer<typeof pseSchema>;
type Metodo = "TARJETA" | "PSE";

const WOMPI_WIDGET_SRC = "https://checkout.wompi.co/widget.js";

type WidgetCheckoutOptions = {
  currency: string;
  amountInCents: number;
  reference: string;
  publicKey: string;
  signature: { integrity: string };
  redirectUrl?: string;
};

type WidgetCheckoutResult = {
  transaction: { id: string; status: string };
};

type WidgetCheckoutCallback = (result: WidgetCheckoutResult) => void;

type WidgetCheckoutInstance = {
  // El SDK oficial exige un callback y lo invoca al terminar la transacción
  // dentro del widget con { transaction }. Sin él, open() lanza una cadena y
  // el modal nunca se muestra.
  open: (callback: WidgetCheckoutCallback) => void;
};

type WidgetCheckoutConstructor = new (
  options: WidgetCheckoutOptions,
) => WidgetCheckoutInstance;

declare global {
  interface Window {
    WidgetCheckout?: WidgetCheckoutConstructor;
  }
}

type WidgetLocation = { origin: string; protocol: string; hostname: string };

function isLoopbackHost(hostname: string): boolean {
  const host = hostname.trim().toLowerCase().replace(/^\[|\]$/g, "");
  return (
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host === "::1" ||
    /^127(?:\.\d{1,3}){3}$/.test(host)
  );
}

// CloudFront responde 403 cuando el redirect-url apunta a localhost, y un
// origen sin HTTPS tampoco sirve como retorno público. En ambos casos la clave
// se omite por completo; en un despliegue HTTPS público se conserva.
export function widgetRedirectUrl(
  inicio: Pick<WompiInicio, "id_compra">,
  location: WidgetLocation,
): string | undefined {
  if (location.protocol !== "https:" || isLoopbackHost(location.hostname)) {
    return undefined;
  }
  return `${location.origin}/compra/resultado/${inicio.id_compra}`;
}

// Con redirectUrl la navegación la hace Wompi. Sin él (desarrollo local) el
// callback mueve al usuario a la página de resultados, que vuelve a consultar
// al backend; el resultado del widget nunca se interpreta aquí.
export function widgetResultPath(
  inicio: Pick<WompiInicio, "id_compra">,
  redirectUrl: string | undefined,
): string | null {
  return redirectUrl ? null : `/compra/resultado/${inicio.id_compra}`;
}

// El script oficial se carga una sola vez: la promesa queda asociada al nodo
// insertado, de modo que dos clics o dos renders no lo inyecten de nuevo.
const wompiScriptLoads = new WeakMap<HTMLScriptElement, Promise<void>>();

function loadWompiWidgetScript(): Promise<void> {
  if (window.WidgetCheckout) return Promise.resolve();

  const present = document.querySelector<HTMLScriptElement>("script[data-wompi-widget]");
  if (present) {
    const pending = wompiScriptLoads.get(present);
    if (pending) return pending;
    present.remove();
  }

  const script = document.createElement("script");
  script.src = WOMPI_WIDGET_SRC;
  script.async = true;
  script.dataset.wompiWidget = "widget";

  const loading = new Promise<void>((resolve, reject) => {
    script.addEventListener(
      "load",
      () => {
        if (window.WidgetCheckout) {
          resolve();
          return;
        }
        reject(new Error("La pasarela de pagos no se inicializó correctamente."));
      },
      { once: true },
    );
    script.addEventListener(
      "error",
      () => {
        reject(new Error("No se pudo cargar la pasarela de pagos de Wompi."));
      },
      { once: true },
    );
  });

  wompiScriptLoads.set(script, loading);
  // Una carga fallida debe poder reintentarse: se descarta el nodo inválido.
  loading.catch(() => {
    wompiScriptLoads.delete(script);
    script.remove();
  });
  document.head.appendChild(script);
  return loading;
}

export function widgetCheckoutOptions(
  inicio: WompiInicio,
  redirectUrl: string | undefined,
): WidgetCheckoutOptions {
  return {
    currency: inicio.moneda,
    amountInCents: inicio.monto_centavos,
    reference: inicio.referencia,
    publicKey: inicio.llave_publica,
    signature: { integrity: inicio.firma_integridad },
    ...(redirectUrl ? { redirectUrl } : {}),
  };
}

function openWompiWidget(
  inicio: WompiInicio,
  redirectUrl: string | undefined,
  onFinished: () => void,
): void {
  const Widget = window.WidgetCheckout;
  if (!Widget) throw new Error("La pasarela de pagos de Wompi no está disponible.");
  new Widget(widgetCheckoutOptions(inicio, redirectUrl)).open(onFinished);
}

const WIDGET_FAILURE_FALLBACK = "No se pudo abrir la pasarela de pagos de Wompi.";

// El SDK lanza cadenas («Wompi Widget Error: …»), no Error, y el texto puede
// arrastrar claves o firmas. Se normaliza y se redacta el token completo antes
// de mostrarlo, incluidos guiones y guiones bajos internos.
const SENSITIVE_WIDGET_TEXT: Array<[RegExp, string]> = [
  [/\bpub_(?:test|prod)_[A-Za-z0-9_-]+/g, "[redactado]"],
  [/\bprv_(?:test|prod)_[A-Za-z0-9_-]+/g, "[redactado]"],
  [/\b(?:test|prod)_(?:integrity|events)_[A-Za-z0-9_-]+/g, "[redactado]"],
  [/\b[0-9a-f]{32,}\b/gi, "[redactado]"],
];

function describeWidgetFailure(failure: unknown): string {
  const raw =
    failure instanceof Error
      ? failure.message
      : typeof failure === "string"
        ? failure
        : "";
  const detail = raw
    .replace(/^Wompi Widget Error:?\s*/i, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!detail) return WIDGET_FAILURE_FALLBACK;
  const safe = SENSITIVE_WIDGET_TEXT.reduce(
    (text, [pattern, replacement]) => text.replace(pattern, replacement),
    detail,
  ).slice(0, 160);
  return `${WIDGET_FAILURE_FALLBACK} Detalle del SDK: ${safe}`;
}

function WompiSandboxPanel({ idCompra }: { idCompra: number }) {
  return (
    <section className="card">
      <h2 className="font-display text-2xl font-bold text-navy-900">
        Pago con Wompi
      </h2>
      <p
        className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm font-medium text-amber-900"
        role="status"
      >
        Ambiente de pruebas (Sandbox). No se realizan cobros reales.
      </p>
      <p className="mt-3 text-sm leading-relaxed text-slate-600">
        Los datos de la tarjeta se ingresan únicamente dentro de la pasarela de
        Wompi. Esta página no solicita ni almacena datos de tarjeta.
      </p>
      <p className="mt-2 text-sm leading-relaxed text-slate-600">
        La reserva de las sillas se mantiene durante 10 minutos desde que
        confirmaste la compra.
      </p>
      <Link
        to={`/compra/resultado/${idCompra}`}
        className="mt-4 inline-flex text-sm font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4"
      >
        Consultar el estado del pago
      </Link>
    </section>
  );
}

function parseSeatIds(value: string): number[] | null {
  if (!value) return [];
  const ids = value.split(",").map(Number);
  if (ids.length > MAX_SEATS || new Set(ids).size !== ids.length ||
      ids.some((id) => !Number.isSafeInteger(id) || id <= 0)) return null;
  return ids;
}

export function PurchasePage() {
  const [searchParams] = useSearchParams();
  const viajeId = Number(searchParams.get("id_viaje"));
  const sillasParam = searchParams.get("sillas") ?? "";
  // `continuar=1` sólo lo genera el botón «Continuar con el pago» del aviso de
  // compra pendiente: expresa una intención de navegación, nunca una identidad.
  const continuarDirecto = searchParams.get("continuar") === "1";
  return (
    <PurchaseCheckout
      key={`${viajeId}:${sillasParam}`}
      viajeId={viajeId}
      sillasParam={sillasParam}
      continuarDirecto={continuarDirecto}
    />
  );
}

function PurchaseCheckout({
  viajeId,
  sillasParam,
  continuarDirecto,
}: {
  viajeId: number;
  sillasParam: string;
  continuarDirecto: boolean;
}) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const [selectedIds, setSelectedIds] = useState(() => parseSeatIds(sillasParam));
  const seatIds = selectedIds ?? [];
  const [conflictingIds, setConflictingIds] = useState<number[]>([]);
  const [compra, setCompra] = useState<CompraEnCurso | null>(null);
  const [compraAbandonada, setCompraAbandonada] = useState<number | null>(null);
  const [pago, setPago] = useState<Pago | null>(null);
  const [metodo, setMetodo] = useState<Metodo>("TARJETA");
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [recuperacion, setRecuperacion] = useState<EstadoRecuperacion>("inactivo");

  // El identificador de la compra nunca se guarda en el navegador: el backend
  // es la única fuente de verdad sobre la compra activa del usuario. La
  // consulta es la compartida con la cabecera y Mis tiquetes (D1).
  const {
    compra: pendienteReal,
    error: pendienteError,
    refetch: refetchPendiente,
    esSesionExpirada: pendienteSesionExpirada,
  } = usePendingPurchase();
  const pendiente =
    pendienteReal && pendienteReal.id_compra !== compraAbandonada
      ? pendienteReal
      : null;

  // S9: si el usuario llega al checkout con una compra activa que no creó en
  // esta sesión (recarga, retroceso o enlace guardado), primero ve el aviso con
  // las opciones de continuar o abandonar; sólo al continuar se adopta como
  // compra en curso del checkout. La excepción es la navegación explícita desde
  // ese mismo aviso, que llega con `continuar=1`.
  const mostrarAviso = Boolean(pendiente) && !compra && !continuarDirecto;
  useEffect(() => {
    if (continuarDirecto && pendiente && !compra) setCompra(pendiente);
  }, [continuarDirecto, pendiente, compra]);

  const idViaje = compra?.id_viaje ?? viajeId;
  const viajeKey = ["viaje", idViaje] as const;

  const viajeQuery = useQuery({
    queryKey: viajeKey,
    queryFn: () => api.getViaje(idViaje),
    enabled: Number.isFinite(idViaje) && idViaje > 0,
    refetchOnMount: "always",
  });
  const refreshClock = useDepartureClock(compra ? undefined : viajeQuery.data?.fecha_hora_salida);

  const {
    control,
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<CompraForm>({
    resolver: zodResolver(compraSchema),
    defaultValues: { pasajeros: seatIds.map(() => ({ nombre: "", documento: "" })) },
  });

  const { fields, remove } = useFieldArray({
    control,
    name: "pasajeros",
  });

  const cardForm = useForm<CardForm>({
    resolver: zodResolver(cardSchema),
    defaultValues: {
      token_tarjeta: "tok_prueba_visa",
      ultimos4: "4242",
      franquicia: "VISA",
    },
  });

  const pseForm = useForm<PseForm>({
    resolver: zodResolver(pseSchema),
    defaultValues: {
      banco: "Bancolombia",
      referencia_pse: "PSE-DEMO-123",
    },
  });

  // R4-003: el 409 `compra_activa_existente` se resuelve consultando de nuevo
  // la compra pendiente con un estado propio. Nunca abandona ni crea nada, y
  // tampoco reinicia la expiración: sólo lee el estado real del backend.
  const recuperarPendiente = useCallback(async () => {
    setRecuperacion("recuperando");
    const resultado = await refetchPendiente();
    if (resultado.status === "error") {
      // Una sesión vencida necesita volver a ingresar; cualquier otro fallo
      // (red, 5xx, cuerpo inválido) se puede reintentar sin crear una compra.
      const sesionVencida =
        resultado.error instanceof ApiError &&
        (resultado.error.status === 401 || resultado.error.status === 403);
      setRecuperacion(sesionVencida ? "sesion-expirada" : "fallo");
      return;
    }
    setRecuperacion(resultado.data ? "inactivo" : "sin-compra");
  }, [refetchPendiente]);

  const compraMutation = useMutation({
    mutationFn: api.createCompra,
    onSuccess: (data) => {
      setCompra(data);
      setSelectionError(null);
      queryClient.invalidateQueries({ queryKey: viajeKey, exact: true });
    },
    onError: async (error, submission) => {
      if (!(error instanceof ApiError) || error.status !== 409) return;

      // C3: el usuario ya tiene una compra activa. Se consulta de nuevo su
      // estado real en lugar de mostrarlo como un error crudo o tratarlo como
      // conflicto de sillas. R4-003: la recuperación es explícita y su
      // resultado siempre es visible, incluido el fallo.
      if (error.code === "compra_activa_existente") {
        setConflictingIds([]);
        setSelectionError(null);
        await recuperarPendiente();
        return;
      }

      const { data, isError } = await viajeQuery.refetch();
      const submittedIds = submission.pasajeros.map((pasajero) => pasajero.id_silla);
      const lost = data && !isError ? unavailableSeatIds(data, submittedIds) : [];
      // A 409 overrides the snapshot. If we cannot locate the conflict,
      // require a fresh selection instead of allowing the same retry.
      setConflictingIds(lost.length ? lost : submittedIds);
    },
  });

  const pagoMutation = useMutation({
    mutationFn: async () => {
      if (!compra) throw new Error("La compra no está lista");
      if (metodo === "TARJETA") {
        const data = await cardForm.trigger();
        if (!data) throw new Error("Revise los datos de la tarjeta");
        const values = cardForm.getValues();
        return api.payTarjeta({
          id_compra: compra.id_compra,
          token_tarjeta: values.token_tarjeta,
          ultimos4: values.ultimos4,
          franquicia: values.franquicia,
        });
      }
      const data = await pseForm.trigger();
      if (!data) throw new Error("Revise los datos de PSE");
      const values = pseForm.getValues();
      return api.payPse({
        id_compra: compra.id_compra,
        banco: values.banco,
        referencia_pse: values.referencia_pse,
      });
    },
    onSuccess: (data) => {
      setPago(data);
      queryClient.invalidateQueries({ queryKey: ["tiquetes"] });
      queryClient.invalidateQueries({ queryKey: viajeKey, exact: true });
      // Un pago confirmado deja de ser una compra pendiente (S10).
      queryClient.invalidateQueries({ queryKey: PENDING_PURCHASE_KEY });
    },
  });

  // Wompi se habilita por construcción; el flujo simulado sigue disponible
  // cuando el flag no está activo.
  const wompiEnabled = wompiConfiguracion().habilitado;
  const [wompiError, setWompiError] = useState<string | null>(null);
  const wompiAlive = useRef(true);
  const wompiStarting = useRef(false);

  useEffect(() => {
    wompiAlive.current = true;
    return () => {
      wompiAlive.current = false;
    };
  }, []);

  const wompiMutation = useMutation({
    mutationFn: async (): Promise<WompiInicio | null> => {
      if (!compra) throw new Error("La compra no está lista");
      // Un doble clic no debe duplicar ni el inicio ni la carga del script.
      if (wompiStarting.current) return null;
      wompiStarting.current = true;
      try {
        const inicio = await api.iniciarPagoWompi(compra.id_compra);
        await loadWompiWidgetScript();
        return inicio;
      } finally {
        wompiStarting.current = false;
      }
    },
    onSuccess: (inicio) => {
      if (!inicio || !wompiAlive.current) return;
      setWompiError(null);
      const redirectUrl = widgetRedirectUrl(inicio, window.location);
      try {
        openWompiWidget(inicio, redirectUrl, () => {
          // El callback ignora el resultado del widget: solo navega cuando
          // Wompi no puede redirigir. La autoridad financiera es el backend
          // (webhook firmado y consulta con llave privada).
          const target = widgetResultPath(inicio, redirectUrl);
          if (target && wompiAlive.current) navigate(target);
        });
      } catch (failure) {
        setWompiError(describeWidgetFailure(failure));
      }
    },
    onError: (failure) => {
      if (!wompiAlive.current) return;
      setWompiError(
        failure instanceof Error
          ? failure.message
          : "No fue posible iniciar el pago con Wompi.",
      );
    },
  });

  const expiration = compra?.fecha_hora_expiracion ?? compra?.reservas[0]?.fecha_hora_expiracion;
  // S12: el contador se calcula con la expiración del backend y, al llegar a
  // cero, refresca una sola vez el estado real y la disponibilidad.
  const remaining = usePurchaseCountdown(expiration, compra?.id_viaje);

  if (!Number.isFinite(idViaje) || idViaje <= 0) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <ErrorState message="Falta el identificador del viaje en la URL. Vuelva a buscar un viaje." />
      </div>
    );
  }

  if (mostrarAviso && pendiente) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <PendingPurchaseNotice
          compra={pendiente}
          onContinue={() => setCompra(pendiente)}
          onAbandoned={(abandono) => {
            setCompraAbandonada(abandono.id_compra);
            setCompra(null);
            setPago(null);
          }}
          // Cerrar la advertencia no crea ni abandona nada: sólo devuelve al
          // usuario a la consulta de viajes (S5).
          onDismiss={() => navigate(`/viajes/${pendiente.id_viaje}`)}
        />
      </div>
    );
  }

  if (viajeQuery.isLoading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <LoadingState message="Preparando la compra…" />
      </div>
    );
  }

  if (!viajeQuery.data) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <ErrorState
          message={
            viajeQuery.error instanceof Error
              ? viajeQuery.error.message
              : "No se encontró el viaje"
          }
        />
      </div>
    );
  }

  const viaje = viajeQuery.data;
  const noLongerFree = unavailableSeatIds(viaje, seatIds);
  const hasConflict = seatIds.some((id) => conflictingIds.includes(id));
  const purchaseBlock = viajeQuery.isError
    ? "No se pudo actualizar la disponibilidad."
    : tripPurchaseBlock(viaje) ??
      (selectedIds === null ? `Selecciona entre 1 y ${MAX_SEATS} sillas distintas en el mapa.` : null) ??
      (noLongerFree.length || hasConflict ? "La disponibilidad cambió. Revisa las sillas antes de continuar." : null);
  const seatNumber = (id: number) => viaje.sillas.find((silla) => silla.id_silla === id)?.numero ?? id;
  const fare = formatTripAmount(viaje.tarifa_base) ?? "Tarifa no disponible";
  const total = compra
    ? formatTripAmount(compra.total) ?? "Total no disponible"
    : seatIds.length ? formatTripAmount(viaje.tarifa_base, seatIds.length) ?? "Tarifa no disponible" : "—";

  const removeSeat = (index: number) => {
    setSelectedIds(seatIds.filter((_, seatIndex) => seatIndex !== index));
    setSelectionError(null);
    remove(index);
  };

  const onSubmitCompra = (data: CompraForm) => {
    // Una compra ya activa se continúa, nunca se duplica.
    if (compra) return;
    const latestTrip = queryClient.getQueryState<ViajeDetalle>(viajeKey);
    if (!latestTrip?.data || latestTrip.fetchStatus === "fetching" || latestTrip.status === "error" ||
        tripPurchaseBlock(latestTrip.data) || unavailableSeatIds(latestTrip.data, seatIds).length) {
      refreshClock();
      return;
    }
    if (compraMutation.isPending || hasConflict || !seatIds.length) return;
    if (data.pasajeros.length !== seatIds.length) {
      setSelectionError(
        "La cantidad de pasajeros no coincide con las sillas seleccionadas.",
      );
      return;
    }
    compraMutation.mutate({
      id_viaje: viaje.id_viaje,
      pasajeros: data.pasajeros.map((pasajero, index) => ({
        ...pasajero,
        id_silla: seatIds[index],
      })),
    });
  };

  return (
    <div>
      {compra && (
        <div
          className={`border-y ${
            remaining > 0
              ? "border-amber-200 bg-amber-50"
              : "border-red-200 bg-red-50"
          }`}
        >
          <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-2 px-4 py-4 sm:flex-row sm:items-center sm:px-6">
            <p className="flex items-center gap-3 font-display text-lg font-bold text-navy-900">
              <ClockIcon
                className={`h-7 w-7 ${
                  remaining > 0 ? "text-brand" : "text-red-600"
                }`}
              />
              Tiempo restante para completar el pago:
            </p>
            <p
              className={`font-display text-3xl font-bold tabular-nums ${
                remaining > 0 ? "text-brand" : "text-red-600"
              }`}
              aria-live="polite"
            >
              {formatRemainingTime(remaining)}
            </p>
          </div>
        </div>
      )}

      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        {pendienteError && recuperacion === "inactivo" && (
          <div className="mb-6">
            <PendingPurchaseQueryError
              error={pendienteError}
              esSesionExpirada={pendienteSesionExpirada}
              onRetry={() => void refetchPendiente()}
            />
          </div>
        )}

        <SearchSummary
          origen={viaje.origen}
          destino={viaje.destino}
          fecha={formatDateTime(viaje.fecha_hora_salida)}
          modifyTo={`/viajes/${viaje.id_viaje}`}
        />

        <div className="mt-7">
          <h1 className="section-title">Finaliza tu compra</h1>
          <p className="section-subtitle">
            {compra
              ? wompiEnabled
                ? "Completa el pago en la pasarela Sandbox antes de que venza la reserva."
                : "Completa el pago simulado antes de que venza la reserva."
              : "Revisa los datos de los pasajeros y reserva tus sillas."}
          </p>
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <div className="space-y-6">
            {!compra && (
              <section className="card">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="font-display text-2xl font-bold text-navy-900">
                      Pasajeros
                    </h2>
                    <p className="mt-1 text-sm text-slate-600">
                      Un pasajero por cada silla seleccionada.
                    </p>
                  </div>
                  <Link
                    to={`/viajes/${viaje.id_viaje}`}
                    className="text-sm font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4"
                  >
                    Cambiar sillas
                  </Link>
                </div>

                {seatIds.length === 0 ? (
                  <div className="mt-5 rounded-lg bg-surface p-5 text-sm text-slate-600">
                    No has seleccionado sillas.{" "}
                    <Link
                      to={`/viajes/${viaje.id_viaje}`}
                      className="font-semibold text-brand-dark underline"
                    >
                      Selecciona tus sillas
                    </Link>{" "}
                    para continuar.
                  </div>
                ) : (
                  <div className="mt-5 space-y-5">
                    {fields.map((field, index) => (
                      <div
                        key={field.id}
                        className="border-b border-line pb-5 last:border-0 last:pb-0"
                      >
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <h3 className="font-display text-lg font-bold text-navy-900">
                              Pasajero {index + 1}
                            </h3>
                            <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-bold text-sky-800">
                              Silla {seatNumber(seatIds[index])}
                              {noLongerFree.includes(seatIds[index]) ? " · No disponible" : ""}
                            </span>
                          </div>
                          <button
                            type="button"
                            className="text-xs font-semibold text-red-600 hover:underline"
                            disabled={compraMutation.isPending}
                            onClick={() => removeSeat(index)}
                          >
                            Quitar silla
                          </button>
                        </div>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <label
                              htmlFor={`pasajeros.${index}.nombre`}
                              className="label-field"
                            >
                              Nombre completo
                            </label>
                            <input
                              id={`pasajeros.${index}.nombre`}
                              className="input-field"
                              placeholder="Ingresa el nombre completo"
                              {...register(`pasajeros.${index}.nombre`)}
                            />
                            {errors.pasajeros?.[index]?.nombre && (
                              <p className="field-error">
                                {errors.pasajeros[index]?.nombre?.message}
                              </p>
                            )}
                          </div>
                          <div>
                            <label
                              htmlFor={`pasajeros.${index}.documento`}
                              className="label-field"
                            >
                              Documento de identidad
                            </label>
                            <input
                              id={`pasajeros.${index}.documento`}
                              className="input-field"
                              placeholder="Ingresa el número de documento"
                              {...register(`pasajeros.${index}.documento`)}
                            />
                            {errors.pasajeros?.[index]?.documento && (
                              <p className="field-error">
                                {errors.pasajeros[index]?.documento?.message}
                              </p>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {!compraMutation.isPending && purchaseBlock && (
                  <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" role="alert">
                    <p>{purchaseBlock}</p>
                    <Link className="font-semibold underline" to={`/viajes/${viaje.id_viaje}`}>
                      Volver al mapa de sillas
                    </Link>
                  </div>
                )}

                {selectionError && (
                  <p className="mt-4 text-sm font-medium text-red-600" role="alert">
                    {selectionError}
                  </p>
                )}

                {recuperacion === "recuperando" && (
                  <p className="mt-4 text-sm font-medium text-slate-600" role="status">
                    Recuperando tu compra pendiente…
                  </p>
                )}

                {recuperacion === "fallo" && (
                  <div
                    className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
                    role="alert"
                  >
                    <p>No pudimos recuperar tu compra pendiente. Inténtalo de nuevo.</p>
                    <button
                      type="button"
                      className="btn-secondary mt-3"
                      onClick={() => void recuperarPendiente()}
                    >
                      Reintentar
                    </button>
                  </div>
                )}

                {recuperacion === "sesion-expirada" && (
                  <div
                    className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
                    role="alert"
                  >
                    <p>
                      Tu sesión expiró. Vuelve a ingresar para recuperar tu compra
                      pendiente.
                    </p>
                    <Link to="/ingresar" className="btn-primary mt-3 inline-flex">
                      Volver a ingresar
                    </Link>
                  </div>
                )}

                {recuperacion === "sin-compra" && (
                  <div
                    className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
                    role="alert"
                  >
                    <p>
                      Tu compra pendiente ya no está disponible porque la reserva
                      venció. Puedes volver a seleccionar las sillas para iniciar otra
                      compra.
                    </p>
                    <Link
                      className="font-semibold underline"
                      to={`/viajes/${viaje.id_viaje}`}
                    >
                      Volver al mapa de sillas
                    </Link>
                  </div>
                )}
              </section>
            )}

            {compra && (
              <>
                <section className="card">
                  <h2 className="font-display text-2xl font-bold text-navy-900">
                    Pasajeros
                  </h2>
                  <div className="mt-4 space-y-3">
                    {compra.pasajeros.map((pasajero, index) => {
                      const reserva = compra.reservas[index];
                      return (
                        <div
                          key={pasajero.id_pasajero}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-surface px-4 py-3"
                        >
                          <div>
                            <p className="font-semibold text-navy-900">
                              {pasajero.nombre}
                            </p>
                            <p className="text-xs text-slate-500">
                              Documento {pasajero.documento}
                            </p>
                          </div>
                          <span className="rounded-full bg-white px-3 py-1 text-xs font-bold text-navy-900 ring-1 ring-line">
                            Silla {reserva?.numero_silla ?? reserva?.id_silla}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </section>

                {!pago && wompiEnabled && (
                  <WompiSandboxPanel idCompra={compra.id_compra} />
                )}

                {!pago && !wompiEnabled ? (
                  <section className="card">
                    <h2 className="font-display text-2xl font-bold text-navy-900">
                      Método de pago
                    </h2>
                    <p className="mt-1 text-sm text-slate-600">
                      Ambos métodos son simulados. No se procesan cobros reales.
                    </p>

                    <div className="mt-4 grid gap-3 sm:grid-cols-2">
                      {(
                        [
                          { id: "TARJETA", label: "Tarjeta (simulada)" },
                          { id: "PSE", label: "PSE (simulado)" },
                        ] as const
                      ).map((option) => (
                        <button
                          key={option.id}
                          type="button"
                          className={`flex items-center gap-3 rounded-lg border px-4 py-3 text-left text-sm font-semibold transition ${
                            metodo === option.id
                              ? "border-navy-900 bg-sky-50 text-navy-900 ring-1 ring-navy-900"
                              : "border-line bg-white text-slate-700 hover:border-navy-700"
                          }`}
                          onClick={() => setMetodo(option.id)}
                          aria-pressed={metodo === option.id}
                        >
                          <span
                            className={`flex h-5 w-5 items-center justify-center rounded-full border-2 ${
                              metodo === option.id
                                ? "border-navy-900"
                                : "border-slate-300"
                            }`}
                          >
                            {metodo === option.id && (
                              <span className="h-2.5 w-2.5 rounded-full bg-navy-900" />
                            )}
                          </span>
                          {option.label}
                        </button>
                      ))}
                    </div>

                    <form
                      id="payment-form"
                      className="mt-5"
                      onSubmit={(event) => {
                        event.preventDefault();
                        pagoMutation.mutate();
                      }}
                    >
                      {metodo === "TARJETA" ? (
                        <div className="grid gap-3 sm:grid-cols-3">
                          <div className="sm:col-span-3">
                            <label htmlFor="token_tarjeta" className="label-field">
                              Token de tarjeta simulada
                            </label>
                            <input
                              id="token_tarjeta"
                              className="input-field"
                              {...cardForm.register("token_tarjeta")}
                            />
                            {cardForm.formState.errors.token_tarjeta && (
                              <p className="field-error">
                                {cardForm.formState.errors.token_tarjeta.message}
                              </p>
                            )}
                          </div>
                          <div>
                            <label htmlFor="ultimos4" className="label-field">
                              Últimos 4 dígitos
                            </label>
                            <input
                              id="ultimos4"
                              inputMode="numeric"
                              maxLength={4}
                              className="input-field"
                              {...cardForm.register("ultimos4")}
                            />
                            {cardForm.formState.errors.ultimos4 && (
                              <p className="field-error">
                                {cardForm.formState.errors.ultimos4.message}
                              </p>
                            )}
                          </div>
                          <div>
                            <label htmlFor="franquicia" className="label-field">
                              Franquicia
                            </label>
                            <input
                              id="franquicia"
                              className="input-field"
                              {...cardForm.register("franquicia")}
                            />
                            {cardForm.formState.errors.franquicia && (
                              <p className="field-error">
                                {cardForm.formState.errors.franquicia.message}
                              </p>
                            )}
                          </div>
                          <p className="flex items-start gap-2 text-xs leading-relaxed text-slate-500 sm:col-span-3">
                            <AlertTriangleIcon className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                            No se solicita número completo ni CVV. Para probar un
                            rechazo use últimos 4 “0000” o un token con “RECHAZ”.
                          </p>
                        </div>
                      ) : (
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <label htmlFor="banco" className="label-field">
                              Banco
                            </label>
                            <input
                              id="banco"
                              className="input-field"
                              {...pseForm.register("banco")}
                            />
                            {pseForm.formState.errors.banco && (
                              <p className="field-error">
                                {pseForm.formState.errors.banco.message}
                              </p>
                            )}
                          </div>
                          <div>
                            <label
                              htmlFor="referencia_pse"
                              className="label-field"
                            >
                              Referencia PSE
                            </label>
                            <input
                              id="referencia_pse"
                              className="input-field"
                              {...pseForm.register("referencia_pse")}
                            />
                            {pseForm.formState.errors.referencia_pse && (
                              <p className="field-error">
                                {pseForm.formState.errors.referencia_pse.message}
                              </p>
                            )}
                          </div>
                          <p className="text-xs text-slate-500 sm:col-span-2">
                            Pago PSE simulado. No se conecta con una entidad
                            bancaria real.
                          </p>
                        </div>
                      )}
                    </form>
                  </section>
                ) : pago ? (
                  <section
                    className={`card ${
                      pago.estado === "APROBADO"
                        ? "border-emerald-200 bg-emerald-50"
                        : "border-red-200 bg-red-50"
                    }`}
                    role="status"
                  >
                    <div className="flex items-start gap-3">
                      {pago.estado === "APROBADO" ? (
                        <CheckCircleIcon className="h-8 w-8 shrink-0 text-emerald-700" />
                      ) : (
                        <AlertTriangleIcon className="h-8 w-8 shrink-0 text-red-600" />
                      )}
                      <div>
                        <h2 className="font-display text-2xl font-bold text-navy-900">
                          Pago {pago.estado.toLowerCase()}
                        </h2>
                        <p className="mt-1 text-sm text-slate-700">
                          {pago.mensaje} · Referencia {pago.referencia_pasarela}
                        </p>
                        {pago.estado === "APROBADO" ? (
                          <Link
                            to="/mis-tiquetes"
                            className="mt-4 inline-flex font-semibold text-navy-900 underline decoration-brand decoration-2 underline-offset-4"
                          >
                            Ver mis tiquetes
                          </Link>
                        ) : (
                          <p className="mt-3 text-sm text-slate-600">
                            La compra quedó rechazada y las sillas fueron
                            liberadas.
                          </p>
                        )}
                      </div>
                    </div>
                  </section>
                ) : null}
              </>
            )}
          </div>

          <aside className="h-fit rounded-xl border border-line bg-white p-6 shadow-sm lg:sticky lg:top-24">
            <h2 className="font-display text-2xl font-bold text-navy-900">
              Resumen de compra
            </h2>

            <div className="mt-4 space-y-2 border-b border-line pb-4 text-sm">
              {compra
                ? compra.reservas.map((reserva) => (
                    <div
                      key={reserva.id_reserva}
                      className="flex justify-between gap-3"
                    >
                      <span className="flex items-center gap-2 text-slate-700">
                        <SeatIcon className="h-4 w-4 text-emerald-700" />
                        Silla {reserva.numero_silla ?? reserva.id_silla}
                      </span>
                    </div>
                  ))
                : seatIds.map((id) => (
                    <div key={id} className="flex justify-between gap-3">
                      <span className="flex items-center gap-2 text-slate-700">
                        <SeatIcon className="h-4 w-4 text-emerald-700" />
                        Silla {seatNumber(id)}
                      </span>
                      <span className="font-medium text-navy-900">{fare}</span>
                    </div>
                  ))}
            </div>

            <div className="mt-4 flex items-end justify-between">
              <span className="font-display text-lg font-bold text-navy-900">
                {compra ? "Total" : "Total estimado"}
              </span>
              <span className="font-display text-3xl font-bold text-navy-900">
                {total}
              </span>
            </div>

            {!compra ? (
              <button
                type="button"
                className="btn-primary mt-5 w-full"
                disabled={
                  !seatIds.length || !!purchaseBlock || viajeQuery.isFetching || compraMutation.isPending
                }
                onClick={handleSubmit(onSubmitCompra)}
              >
                {compraMutation.isPending
                  ? "Reservando…"
                  : "Reservar sillas y continuar"}
              </button>
            ) : wompiEnabled ? (
              <button
                type="button"
                className="btn-primary mt-5 w-full"
                disabled={remaining === 0 || wompiMutation.isPending}
                onClick={() => {
                  if (wompiMutation.isPending) return;
                  wompiMutation.mutate();
                }}
              >
                {wompiMutation.isPending
                  ? "Abriendo la pasarela…"
                  : "Pagar con Wompi (sandbox)"}
              </button>
            ) : (
              <button
                type="submit"
                form="payment-form"
                className="btn-primary mt-5 w-full"
                disabled={
                  pago !== null || remaining === 0 || pagoMutation.isPending
                }
              >
                {pagoMutation.isPending
                  ? "Procesando pago…"
                  : "Confirmar pago simulado"}
              </button>
            )}

            <p className="mt-4 flex items-start gap-2 text-xs leading-relaxed text-slate-500">
              <ClockIcon className="mt-0.5 h-4 w-4 shrink-0 text-navy-900" />
              {compra
                ? remaining === 0
                  ? "La reserva venció. Vuelve a seleccionar las sillas para intentarlo de nuevo."
                  : "La reserva vence a los 10 minutos. Si vence, las sillas se liberan."
                : "La reserva de 10 minutos se activa al confirmar esta compra."}
            </p>

            {compraMutation.isError &&
              !(compraMutation.error instanceof ApiError && compraMutation.error.status === 409) && (
              <p className="mt-3 text-sm font-medium text-red-600" role="alert">
                {compraMutation.error instanceof Error
                  ? compraMutation.error.message
                  : "No fue posible crear la reserva"}
              </p>
            )}
            {pagoMutation.isError && (
              <p className="mt-3 text-sm font-medium text-red-600" role="alert">
                {pagoMutation.error instanceof Error
                  ? pagoMutation.error.message
                  : "No fue posible procesar el pago"}
              </p>
            )}
            {wompiEnabled && wompiError && (
              <p className="mt-3 text-sm font-medium text-red-600" role="alert">
                {wompiError} Vuelve a intentarlo.
              </p>
            )}
          </aside>
        </div>
      </div>
    </div>
  );
}
