import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { consultAssistant, type AssistantResponse } from "../lib/assistant";
import { formatDateTime, formatMoney } from "../lib/format";

type Turn = { consulta: string; respuesta: AssistantResponse };

export function AssistantPage() {
  const [draft, setDraft] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const consulta = draft.trim();
    if (!consulta || pending) return;
    setPending(true);
    setFailed(false);
    try {
      const respuesta = await consultAssistant(consulta, turns.slice(-3).map((turn) => turn.consulta));
      setTurns([...turns, { consulta, respuesta }]);
      setDraft("");
    } catch {
      setFailed(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="mx-auto max-w-3xl px-4 py-8 sm:px-6" aria-labelledby="assistant-title">
      <h1 id="assistant-title" className="section-title">Asistente de viajes</h1>
      <p className="section-subtitle">Consultá salidas, tarifas y cupos. El asistente no puede reservar ni comprar pasajes.</p>
      <p className="mt-3 text-sm text-muted">
        Prueba local. No ingreses documentos, contraseñas ni datos de pago.
      </p>
      <Link className="mt-3 inline-block font-semibold text-brand-dark underline" to="/viajes">
        Buscar viajes sin el asistente
      </Link>
      <div className="mt-5 space-y-3" role="log" aria-label="Conversación" aria-live="polite">
        {turns.map(({ consulta, respuesta }, index) => (
          <article key={index} className="card space-y-3">
            <p className="break-words font-semibold text-navy-900">Vos: {consulta}</p>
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
          value={draft}
          maxLength={500}
          required
          readOnly={pending}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Ej.: ¿A qué hora salen buses de Pamplona a Cúcuta mañana?"
        />
        {pending && <p role="status">Consultando al asistente…</p>}
        {failed && <p role="alert" className="field-error">El asistente no está disponible. Podés volver a intentar o buscar viajes directamente.</p>}
        <button type="submit" className="btn-primary" disabled={pending || !draft.trim()}>Enviar consulta</button>
      </form>
    </section>
  );
}
