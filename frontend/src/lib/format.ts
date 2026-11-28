const DATE_FORMATTER = new Intl.DateTimeFormat("es-CO", {
  timeZone: "America/Bogota",
  dateStyle: "medium",
  timeStyle: "short",
});

const DATE_ONLY_FORMATTER = new Intl.DateTimeFormat("es-CO", {
  timeZone: "America/Bogota",
  dateStyle: "full",
});

const MONEY_FORMATTER = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

export function formatDateTime(value: string | Date): string {
  return DATE_FORMATTER.format(new Date(value));
}

export function formatTime(value: string | Date): string {
  return new Intl.DateTimeFormat("es-CO", {
    timeZone: "America/Bogota",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(new Date(value));
}

export function formatDateLabel(value: string): string {
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? new Date(`${value}T12:00:00-05:00`)
    : new Date(value);
  return new Intl.DateTimeFormat("es-CO", {
    timeZone: "America/Bogota",
    day: "numeric",
    month: "long",
  }).format(date);
}

export function formatDuration(start: string, end: string): string {
  const minutes = Math.max(
    0,
    Math.round((new Date(end).getTime() - new Date(start).getTime()) / 60000),
  );
  const hours = Math.floor(minutes / 60);
  const remaining = minutes % 60;
  return remaining > 0 ? `${hours} h ${remaining} min` : `${hours} h`;
}

export function getBogotaHour(value: string): number {
  const hour = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Bogota",
    hour: "2-digit",
    hour12: false,
  }).format(new Date(value));
  return Number(hour);
}

export function formatDateOnly(value: string | Date): string {
  return DATE_ONLY_FORMATTER.format(new Date(value));
}

export function formatMoney(value: string | number): string {
  return MONEY_FORMATTER.format(Number(value));
}

export function todayInputValue(): string {
  const now = new Date();
  const offset = now.getTimezoneOffset() * 60_000;
  return new Date(now.getTime() - offset).toISOString().slice(0, 10);
}

export function toIsoFromBogotaInput(value: string): string {
  // Colombia no aplica horario de verano: UTC-05:00 todo el año.
  // datetime-local entrega "YYYY-MM-DDTHH:mm"; se interpreta explícitamente
  // como hora de Bogotá sin depender de la zona del navegador.
  return new Date(`${value}:00-05:00`).toISOString();
}
