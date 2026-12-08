import type { SillaEstadoVisual, SillaMapa } from "../lib/types";

const SEAT_STYLES: Record<SillaEstadoVisual, string> = {
  LIBRE:
    "border-emerald-700/20 bg-[#2e8b22] text-white hover:bg-[#25751b] shadow-[0_3px_0_#1d6614]",
  RESERVADA:
    "border-amber-600/20 bg-[#f2b01e] text-navy-950 shadow-[0_3px_0_#c58b0f]",
  PROPIA:
    "border-2 border-brand bg-brand-soft text-navy-900",
  OCUPADA:
    "border-red-700/20 bg-[#d64545] text-white shadow-[0_3px_0_#ad2f2f]",
  INHABILITADA:
    "border-slate-300 bg-[#9aa5b1] text-white shadow-[0_3px_0_#7b8794]",
};

const SEAT_LABELS: Record<SillaEstadoVisual, string> = {
  LIBRE: "Disponible",
  RESERVADA: "Reservada",
  PROPIA: "Reservada por ti",
  OCUPADA: "Ocupada",
  INHABILITADA: "Inhabilitada",
};

const SEAT_ICONS: Record<SillaEstadoVisual, string> = {
  LIBRE: "○",
  RESERVADA: "◐",
  PROPIA: "★",
  OCUPADA: "●",
  INHABILITADA: "×",
};

// El backend nunca envía "PROPIA": se deriva de las reservas de la compra
// pendiente del propio usuario para distinguirla de una reserva ajena.
function seatVisualState(
  silla: SillaMapa,
  ownSeatIds: number[],
): SillaEstadoVisual {
  return ownSeatIds.includes(silla.id_silla) ? "PROPIA" : silla.estado;
}

type Props = {
  sillas: SillaMapa[];
  selectedIds?: number[];
  ownSeatIds?: number[];
  onToggle?: (silla: SillaMapa) => void;
  maxSelectable?: number;
};

function SeatButton({
  silla,
  estado,
  selected,
  clickable,
  onToggle,
}: {
  silla: SillaMapa;
  estado: SillaEstadoVisual;
  selected: boolean;
  clickable: boolean;
  onToggle?: (silla: SillaMapa) => void;
}) {
  const classes = selected
    ? "border-navy-900 bg-navy-900 text-white shadow-[0_3px_0_#071e34]"
    : SEAT_STYLES[estado];

  return (
    <button
      type="button"
      disabled={!clickable}
      onClick={() => onToggle?.(silla)}
      aria-pressed={selected}
      aria-label={`Silla ${silla.numero}, ${SEAT_LABELS[estado]}${
        selected ? ", seleccionada" : ""
      }`}
      title={`Silla ${silla.numero} · ${SEAT_LABELS[estado]}`}
      className={`relative flex h-12 w-full flex-col items-center justify-center rounded-md border text-xs font-bold transition ${classes} ${
        clickable ? "cursor-pointer" : "cursor-default"
      }`}
    >
      {selected && (
        <span className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-brand text-[11px] font-black text-white ring-2 ring-white">
          ✓
        </span>
      )}
      <span className="text-[11px] leading-none opacity-80">
        {selected ? "✓" : SEAT_ICONS[estado]}
      </span>
      <span className="mt-0.5 text-sm leading-none">{silla.numero}</span>
    </button>
  );
}

export function SeatMap({
  sillas,
  selectedIds = [],
  ownSeatIds = [],
  onToggle,
  maxSelectable = 5,
}: Props) {
  const atLimit = selectedIds.length >= maxSelectable;
  const rows: SillaMapa[][] = [];
  for (let index = 0; index < sillas.length; index += 4) {
    rows.push(sillas.slice(index, index + 4));
  }

  return (
    <div>
      <div className="mb-4 flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-700">
        {(Object.keys(SEAT_LABELS) as SillaEstadoVisual[]).map((estado) => (
          <span key={estado} className="inline-flex items-center gap-1.5">
            <span
              className={`inline-flex h-5 w-6 items-center justify-center rounded text-[10px] font-bold ${SEAT_STYLES[estado]}`}
              aria-hidden="true"
            >
              {SEAT_ICONS[estado]}
            </span>
            {SEAT_LABELS[estado]}
          </span>
        ))}
        <span className="inline-flex items-center gap-1.5">
          <span
            className="inline-flex h-5 w-6 items-center justify-center rounded border border-navy-900 bg-navy-900 text-[10px] font-bold text-white"
            aria-hidden="true"
          >
            ✓
          </span>
          Seleccionada
        </span>
      </div>

      <div className="mx-auto max-w-md rounded-[2rem] border-2 border-slate-300 bg-gradient-to-b from-slate-50 to-white p-4 shadow-inner">
        <div className="mb-4 rounded-xl border border-slate-200 bg-white px-4 py-3">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-500">
            <span className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-full border-2 border-slate-400 text-[10px]">
                ⬤
              </span>
              Frente del bus
            </span>
            <span className="text-[10px] uppercase tracking-widest">Conductor</span>
          </div>
        </div>

        <div
          className="space-y-2"
          aria-label="Mapa de sillas del bus"
          role="group"
        >
          {rows.map((row, rowIndex) => (
            <div
              key={rowIndex}
              className="grid grid-cols-[1fr_1fr_1.25rem_1fr_1fr] items-center gap-2"
            >
              {[0, 1, 2, 3, 4].map((column) => {
                if (column === 2) {
                  return (
                    <div
                      key="pasillo"
                      className="flex h-12 items-center justify-center"
                      aria-hidden="true"
                    >
                      <span className="h-full w-px bg-slate-200" />
                    </div>
                  );
                }
                const seatIndex = column > 2 ? column - 1 : column;
                const silla = row[seatIndex];
                if (!silla) {
                  return <div key={`empty-${column}`} aria-hidden="true" />;
                }
                const selected = selectedIds.includes(silla.id_silla);
                const estado = seatVisualState(silla, ownSeatIds);
                const clickable =
                  Boolean(onToggle) &&
                  estado === "LIBRE" &&
                  (!atLimit || selected);
                return (
                  <SeatButton
                    key={silla.id_silla}
                    silla={silla}
                    estado={estado}
                    selected={selected}
                    clickable={clickable}
                    onToggle={onToggle}
                  />
                );
              })}
            </div>
          ))}
        </div>

        <div className="mt-5 flex items-center justify-center gap-2 text-[10px] uppercase tracking-widest text-slate-400">
          <span className="h-px w-16 bg-slate-200" />
          Pasillo central
          <span className="h-px w-16 bg-slate-200" />
        </div>
      </div>

      {onToggle && atLimit && (
        <p className="mt-3 text-center text-xs font-medium text-amber-700">
          Máximo {maxSelectable} sillas por compra. Quite una selección para
          elegir otra.
        </p>
      )}
    </div>
  );
}
