import { useEffect, useId, useRef, useState, type KeyboardEvent, type Ref } from "react";

import { ApiError, api, isPendingFeature, type Municipio } from "../lib/api";
import { MapPinIcon } from "./Icons";

type Props = {
  label: string;
  value: string;
  onChange: (value: string, municipality?: Municipio) => void;
  onBlur?: () => void;
  inputRef?: Ref<HTMLInputElement>;
  name?: string;
  error?: string;
  geolocation?: boolean;
  manualHint: string;
};

type SearchResult = { term: string; cities: Municipio[]; notice?: string };

function catalogueUnavailable(error: unknown) {
  return isPendingFeature(error) || (error instanceof ApiError && error.status === 404);
}

export function MunicipalityCombobox({
  label, value, onChange, onBlur, inputRef, name, error, geolocation, manualHint,
}: Props) {
  const id = useId();
  const listId = `${id}-list`;
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [result, setResult] = useState<SearchResult>();
  const [locating, setLocating] = useState(false);
  const [locationNotice, setLocationNotice] = useState("");
  const locationRequest = useRef<AbortController | null>(null);
  const term = value.trim();
  const searching = open && term.length >= 2;

  useEffect(() => {
    if (!searching) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const cities = await api.buscarMunicipios({ q: term.slice(0, 100) }, controller.signal);
        if (!controller.signal.aborted) setResult({ term, cities });
      } catch (error) {
        if (!controller.signal.aborted) {
          setResult({ term, cities: [], notice: catalogueUnavailable(error)
            ? "El catálogo de municipios aún no está disponible."
            : "No se pudieron cargar las sugerencias." });
        }
      }
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [searching, term]);

  useEffect(() => () => locationRequest.current?.abort(), []);

  const current = searching && result?.term === term ? result : undefined;
  const groups = new Map<string, Municipio[]>();
  for (const city of current?.cities ?? []) {
    const group = groups.get(city.departamento);
    if (group) group.push(city);
    else groups.set(city.departamento, [city]);
  }
  const options = Array.from(groups.values()).flat();
  const activeCity = options[active];
  const expanded = options.length > 0;
  const optionId = (city: Municipio) => `${listId}-${city.id_ciudad}`;

  const close = () => {
    setOpen(false);
    setActive(-1);
  };

  const cancelLocation = () => {
    locationRequest.current?.abort();
    locationRequest.current = null;
    setLocating(false);
    setLocationNotice("");
  };

  const select = (city: Municipio) => {
    cancelLocation();
    onChange(city.nombre, city);
    close();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) setOpen(true);
      if (expanded) {
        const step = event.key === "ArrowDown" ? 1 : -1;
        const next = active < 0 && step < 0 ? options.length - 1 : (active + step + options.length) % options.length;
        setActive(next);
        document.getElementById(optionId(options[next]))?.scrollIntoView?.({ block: "nearest" });
      }
    } else if (event.key === "Enter" && activeCity) {
      event.preventDefault();
      select(activeCity);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      close();
    }
  };

  const locate = async () => {
    const geo = navigator.geolocation;
    close();
    cancelLocation();
    if (!geo) {
      setLocationNotice(`El navegador no ofrece acceso a tu ubicación. ${manualHint}`);
      return;
    }
    const controller = new AbortController();
    locationRequest.current = controller;
    setLocating(true);
    try {
      const { coords } = await new Promise<GeolocationPosition>((resolve, reject) => {
        geo.getCurrentPosition(resolve, reject, { timeout: 10_000 });
      });
      if (controller.signal.aborted) return;
      // El contrato devuelve los municipios ordenados por cercanía con lat/lon.
      const [city] = await api.buscarMunicipios({ lat: coords.latitude, lon: coords.longitude }, controller.signal);
      if (controller.signal.aborted) return;
      if (city) {
        onChange(city.nombre, city);
        setLocationNotice(`Origen sugerido: ${city.nombre}, ${city.departamento}. Puedes cambiarlo.`);
      } else {
        setLocationNotice(`No se encontró un municipio colombiano cercano. ${manualHint}`);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      const reason = catalogueUnavailable(error)
        ? "La búsqueda por ubicación aún no está disponible."
        : typeof error === "object" && error !== null && "code" in error && error.code === 1
          ? "No diste permiso para acceder a tu ubicación."
          : "No se pudo buscar un municipio con tu ubicación.";
      setLocationNotice(`${reason} ${manualHint}`);
    } finally {
      if (!controller.signal.aborted) {
        locationRequest.current = null;
        setLocating(false);
      }
    }
  };

  return (
    <div className="min-w-0">
      <label className="label-field" htmlFor={id}>{label}</label>
      <div className="relative">
        <MapPinIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-brand" />
        <input
          id={id}
          ref={inputRef}
          name={name}
          className="input-field pl-10"
          placeholder="Escribe un municipio"
          value={value}
          role="combobox"
          autoComplete="off"
          aria-autocomplete="list"
          aria-expanded={expanded}
          aria-controls={expanded ? listId : undefined}
          aria-activedescendant={activeCity ? optionId(activeCity) : undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(event) => {
            cancelLocation();
            setResult(undefined);
            setActive(-1);
            setOpen(true);
            onChange(event.target.value);
          }}
          onFocus={() => setOpen(true)}
          onClick={() => setOpen(true)}
          onBlur={() => { close(); onBlur?.(); }}
          onKeyDown={onKeyDown}
        />
        {expanded && (
          <div id={listId} role="listbox" aria-label={`Municipios para ${label.toLowerCase()}`} className="absolute inset-x-0 top-full z-20 mt-1 max-h-56 overflow-auto rounded-lg border border-line bg-white p-1 shadow-lg">
            {Array.from(groups, ([department, cities], index) => (
              <div key={department} role="group" aria-labelledby={`${listId}-group-${index}`}>
                <div id={`${listId}-group-${index}`} className="px-3 pt-2 text-xs font-semibold text-slate-600">{department}</div>
                {cities.map((city) => (
                  <div
                    key={city.id_ciudad}
                    id={optionId(city)}
                    role="option"
                    aria-selected={activeCity === city}
                    className={`flex min-h-11 cursor-pointer items-center rounded px-3 text-sm text-navy-900 hover:bg-surface ${activeCity === city ? "bg-brand-soft" : ""}`}
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => select(city)}
                  >
                    {city.nombre}
                  </div>
                ))}
              </div>
            ))}
          </div>
        )}
      </div>
      {error && <p id={`${id}-error`} className="field-error">{error}</p>}
      {searching && !expanded && (
        <p className="mt-1 text-xs text-slate-600" role="status">
          {current ? `${current.notice ?? "No se encontraron municipios."} ${manualHint}` : "Buscando municipios…"}
        </p>
      )}
      {geolocation && (
        <button
          type="button"
          className="min-h-11 text-left text-sm font-semibold text-navy-900 underline underline-offset-2 focus-visible:outline-2 disabled:opacity-60"
          onClick={() => void locate()}
          disabled={locating}
        >
          Usar mi ubicación para el origen
        </button>
      )}
      {(locating || locationNotice) && (
        <p className="text-xs text-slate-600" role="status">{locating ? "Buscando el municipio más cercano…" : locationNotice}</p>
      )}
    </div>
  );
}
