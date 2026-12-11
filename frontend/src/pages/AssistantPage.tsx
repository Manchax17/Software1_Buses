import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { AssistantTechnicalError, consultAssistant, type AssistantDiagnostic, type AssistantResponse } from "../lib/assistant";
import { formatDateTime, formatMoney } from "../lib/format";

type Turn = { consulta: string; respuesta: AssistantResponse };

const OUTCOMES = {
  viajes: "Búsqueda de viajes", politica: "Información de política", aclaracion: "Hace falta un dato",
  fuera_de_dominio: "Fuera del dominio", no_autorizada: "Acción no autorizada",
};
const VALIDATION = { no_aplica: "No se necesitó validación del modelo", rechazada: "Rechazada por contrato", aceptada: "Aceptada" };
const OUTPUT = {
  no_aplica: "No se consultó al modelo", no_disponible: "No llegó una respuesta utilizable",
  recibida: "JSON recibido", json_invalido: "No se pudo leer el JSON",
};
const REASONS = {
  conexion_ollama: "Comunicación con Ollama", parseo: "Lectura del JSON", contrato: "Contrato de intención",
  ruta_invalida: "Validación de ciudades", base_datos: "Consulta a PostgreSQL",
};
const KINDS = ["buscar_viajes", "consultar_horarios", "consultar_tarifas", "consultar_disponibilidad",
  "consultar_politicas", "aclaracion", "fuera_de_dominio"];
const FIELDS = ["intencion", "origen", "destino", "fecha", "desde", "hasta", "pasajeros", "tarifa_maxima_cop", "politica", "faltantes"];

function label(values: Record<string, string>, key: unknown): string {
  return typeof key === "string" && Object.hasOwn(values, key) ? values[key] : "—";
}

function displayTime(value: unknown): string {
  return typeof value === "string" && /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(value) ? value : "—";
}

function displayNumber(value: unknown, max = 1_000_000): number | string {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 && value <= max ? value : "—";
}

function DiagnosticPanel({ trace }: { trace: AssistantDiagnostic }) {
  const fields = Array.isArray(trace.campos_presentes) ? FIELDS.filter(key => trace.campos_presentes.includes(key)) : [];
  const db = trace.consulta_bd;
  const memory = trace.filtros_memoria;
  const date = typeof db?.fecha === "string" && /^\d{4}-\d{2}-\d{2}$/.test(db.fecha) ? db.fecha : "Sin fecha";
  return (
    <details open className="card mt-5 space-y-3">
      <summary className="cursor-pointer font-semibold">Diagnóstico del último turno</summary>
      <p className="text-sm text-muted">No se muestran textos crudos, nombres de ciudades, SQL ni datos personales.</p>
      <dl className="space-y-2 text-sm">
        <div><dt className="font-semibold">Contexto enviado</dt><dd>{displayNumber(trace.turnos_historial, 3)} consultas previas</dd></div>
        <div><dt className="font-semibold">Salida de Ollama</dt><dd>{label(OUTPUT, trace.salida)}</dd></div>
        <div><dt className="font-semibold">JSON interpretado</dt><dd>{trace.clasificacion && KINDS.includes(trace.clasificacion) ? trace.clasificacion : "Sin intención reconocida"}; campos presentes: {fields.join(", ") || "ninguno"}</dd></div>
        <div><dt className="font-semibold">Validación</dt><dd>{label(VALIDATION, trace.validacion)}{trace.motivo && ` · ${label(REASONS, trace.motivo)}`}{trace.normalizacion === "aclaracion_de_ruta" && " · Se reconoció una aclaración de ruta"}</dd></div>
        <div><dt className="font-semibold">Consulta a PostgreSQL</dt><dd>{db ? `${db.origen_presente === true && db.destino_presente === true ? "Ruta indicada" : "Ruta no indicada"} · ${date}` : "No se consultó"}</dd></div>
        {memory && <div><dt className="font-semibold">Filtros posteriores en memoria</dt><dd>Salida: {displayTime(memory.desde)} a {displayTime(memory.hasta)} · Cupos mínimos: {displayNumber(memory.pasajeros_minimos, 100)} · Tarifa máxima COP: {displayNumber(memory.tarifa_maxima_cop)}</dd></div>}
        <div><dt className="font-semibold">Filas y resultados</dt><dd>Candidatos: {displayNumber(trace.candidatos)} · Mostrados: {displayNumber(trace.resultados, 8)}</dd></div>
      </dl>
    </details>
  );
}

export function AssistantPage() {
  const [draft, setDraft] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const diagnosticAllowed = import.meta.env.DEV && import.meta.env.VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL === "1";
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [trace, setTrace] = useState<AssistantDiagnostic>();
  const active = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => () => { active.current?.abort(); active.current = null; }, []);

  function resetConversation() {
    const old = active.current;
    active.current = null;
    old?.abort();
    setTurns([]);
    setDraft("");
    setPending(false);
    setFailed(false);
    setTrace(undefined);
    input.current?.focus();
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const consulta = draft.trim();
    if (!consulta || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    const requested = diagnosticAllowed && showDiagnostics;
    setPending(true);
    setFailed(false);
    setTrace(undefined);
    try {
      const respuesta = await consultAssistant(consulta, turns.slice(-3).map((turn) => turn.consulta), {
        signal: controller.signal, diagnostico: requested,
      });
      if (active.current !== controller) return;
      if (requested) setTrace(respuesta.diagnostico);
      setTurns((previous) => [...previous, { consulta, respuesta }]);
      setDraft("");
    } catch (error) {
      if (active.current !== controller) return;
      if (requested && error instanceof AssistantTechnicalError) setTrace(error.diagnostico);
      setFailed(true);
    } finally {
      if (active.current === controller) {
        active.current = null;
        setPending(false);
      }
    }
  }

  return (
    <section className="mx-auto max-w-3xl px-4 py-8 sm:px-6" aria-labelledby="assistant-title">
      <h1 id="assistant-title" className="section-title">Asistente de viajes</h1>
      <p className="section-subtitle">Consultá salidas, tarifas y cupos. El asistente no puede reservar ni comprar pasajes.</p>
      <p className="mt-3 text-sm text-muted">
        Prueba local. No ingreses documentos, contraseñas ni datos de pago.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Link className="font-semibold text-brand-dark underline" to="/viajes">Buscar viajes sin el asistente</Link>
        <button type="button" className="btn-secondary" onClick={resetConversation}>Nueva conversación</button>
      </div>
      <p className="mt-3 text-sm text-muted">Se envían hasta tres consultas anteriores. No se guardan filtros entre turnos: repetí los que sean indispensables.</p>
      {diagnosticAllowed && (
        <label className="mt-5 flex items-center gap-2 text-sm font-semibold">
          <input type="checkbox" checked={showDiagnostics} disabled={pending} onChange={(event) => {
            setShowDiagnostics(event.target.checked);
            setTrace(undefined);
          }} />
          Mostrar diagnóstico local
        </label>
      )}
      {diagnosticAllowed && showDiagnostics && (trace ? <DiagnosticPanel trace={trace} /> : (
        <p className="mt-2 text-sm text-muted">Enviá una consulta para ver sus etapas. La API debe tener habilitado el diagnóstico local.</p>
      ))}
      <div className="mt-5 space-y-3" role="log" aria-label="Conversación" aria-live="polite">
        {turns.map(({ consulta, respuesta }, index) => (
          <article key={index} className="card space-y-3">
            <p className="break-words font-semibold text-navy-900">Vos: {consulta}</p>
            {respuesta.tipo && <p className="text-sm font-semibold text-brand-dark">{label(OUTCOMES, respuesta.tipo)}</p>}
            <p className="break-words">Asistente: {respuesta.mensaje}</p>
            <ul className="space-y-2">
              {respuesta.viajes.map((trip) => (
                <li key={trip.id_viaje} className="rounded-md border border-line p-3">
                  <p className="font-semibold">{trip.origen} → {trip.destino}</p>
                  <p className="text-sm text-muted">{formatDateTime(trip.fecha_hora_salida)} · {formatMoney(trip.tarifa_base)} por pasaje · {trip.sillas_disponibles} sillas</p>
                  <Link className="font-semibold text-brand-dark underline" to={`/viajes/${trip.id_viaje}`} aria-label={`Ver viaje de ${trip.origen} a ${trip.destino}, ${formatDateTime(trip.fecha_hora_salida)}`}>
                    Ver viaje
                  </Link>
                </li>
              ))}
            </ul>
          </article>
        ))}
      </div>
      <form aria-label="Consultar al asistente" className="card mt-5 space-y-3" onSubmit={send}>
        <label className="label-field" htmlFor="consulta-asistente">Tu consulta</label>
        <input
          className="input-field"
          id="consulta-asistente"
          ref={input}
          value={draft}
          maxLength={500}
          required
          readOnly={pending}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Ej.: ¿A qué hora salen buses de Pamplona a Cúcuta mañana?"
        />
        {pending && <p role="status">Consultando al asistente…</p>}
        {failed && <p role="alert" className="field-error">Error técnico. El asistente no está disponible. Podés volver a intentar o buscar viajes directamente.</p>}
        <button type="submit" className="btn-primary" disabled={pending || !draft.trim()}>Enviar consulta</button>
      </form>
    </section>
  );
}
