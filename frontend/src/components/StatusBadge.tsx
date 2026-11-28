const TONES: Record<string, string> = {
  PROGRAMADO: "bg-sky-100 text-sky-800",
  EN_CURSO: "bg-emerald-100 text-emerald-800",
  FINALIZADO: "bg-slate-200 text-slate-700",
  CANCELADO: "bg-slate-200 text-slate-700",
  PENDIENTE_PAGO: "bg-amber-100 text-amber-800",
  PAGADA: "bg-emerald-100 text-emerald-800",
  RECHAZADA: "bg-red-100 text-red-800",
  EXPIRADA: "bg-slate-200 text-slate-700",
  ACTIVA: "bg-amber-100 text-amber-800",
  CONFIRMADA: "bg-emerald-100 text-emerald-800",
  LIBERADA: "bg-slate-200 text-slate-700",
  VENDIDO: "bg-emerald-100 text-emerald-800",
  APROBADO: "bg-emerald-100 text-emerald-800",
  RECHAZADO: "bg-red-100 text-red-800",
  ACTIVO: "bg-emerald-100 text-emerald-800",
  EN_MANTENIMIENTO: "bg-amber-100 text-amber-800",
  INACTIVO: "bg-slate-200 text-slate-700",
};

export function StatusBadge({ estado }: { estado: string }) {
  const tone = TONES[estado] ?? "bg-slate-200 text-slate-700";
  return (
    <span className={`status-pill ${tone}`}>
      {estado.replaceAll("_", " ")}
    </span>
  );
}
