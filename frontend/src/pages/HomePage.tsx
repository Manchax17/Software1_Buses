import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";

import { assistantEnabled } from "../lib/assistant";
import { z } from "zod";

import {
  ArrowRightIcon,
  BusIcon,
  CalendarIcon,
  CardIcon,
  ClockIcon,
  MapPinIcon,
  RouteIcon,
  SearchIcon,
  SeatIcon,
  ShieldCheckIcon,
} from "../components/Icons";
import { api, isPendingFeature } from "../lib/api";
import { formatMoney } from "../lib/format";
import type { Ruta } from "../lib/types";

const searchSchema = z
  .object({
    origen: z.string().trim().min(2, "Escriba la ciudad de origen"),
    destino: z.string().trim().min(2, "Escriba la ciudad de destino"),
    fecha: z.string().optional(),
  })
  .refine((data) => data.origen.toLowerCase() !== data.destino.toLowerCase(), {
    message: "El origen y el destino deben ser distintos",
    path: ["destino"],
  });

type SearchForm = z.infer<typeof searchSchema>;

const DESTINATION_IMAGES: Record<string, { src: string; alt: string }> = {
  Cúcuta: {
    src: "/images/dest-cucuta.webp",
    alt: "Vista panorámica de Cúcuta",
  },
  Pamplona: {
    src: "/images/auth-pamplona.webp",
    alt: "Parque principal de Pamplona",
  },
  "San Gil": {
    src: "/images/hero-mountains.webp",
    alt: "Montañas de Santander",
  },
  Bucaramanga: {
    src: "/images/dest-bucaramanga.webp",
    alt: "Panorámica de Bucaramanga",
  },
  "Villa del Rosario": {
    src: "/images/dest-villa-rosario.webp",
    alt: "Vista de Villa del Rosario",
  },
};

function DestinationCard({ ruta }: { ruta: Ruta }) {
  const image = DESTINATION_IMAGES[ruta.destino] ?? {
    src: "/images/hero-mountains.webp",
    alt: "Paisaje del oriente colombiano",
  };

  return (
    <Link
      to={`/viajes?origen=${encodeURIComponent(ruta.origen)}&destino=${encodeURIComponent(
        ruta.destino,
      )}`}
      className="group overflow-hidden rounded-xl border border-line bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md"
    >
      <div className="relative h-44 overflow-hidden bg-navy-900">
        <img
          src={image.src}
          alt={image.alt}
          className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
          loading="lazy"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-navy-950/35 to-transparent" />
      </div>
      <div className="p-4">
        <h3 className="font-display text-lg font-bold text-navy-900">
          {ruta.origen} a {ruta.destino}
        </h3>
        <p className="mt-1 text-sm text-slate-600">
          Desde{" "}
          <span className="font-bold text-navy-900">
            {formatMoney(ruta.tarifa_base)}
          </span>
        </p>
      </div>
    </Link>
  );
}

export function HomePage() {
  const navigate = useNavigate();
  const rutasQuery = useQuery({
    queryKey: ["rutas"],
    queryFn: () => api.getRutas(),
  });

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<SearchForm>({
    resolver: zodResolver(searchSchema),
    defaultValues: { origen: "Bucaramanga", destino: "Pamplona", fecha: "" },
  });

  const onSubmit = (data: SearchForm) => {
    const params = new URLSearchParams({
      origen: data.origen,
      destino: data.destino,
    });
    if (data.fecha) params.set("fecha", data.fecha);
    navigate(`/viajes?${params.toString()}`);
  };

  const featuredRoutes = (() => {
    const seen = new Set<string>();
    return (rutasQuery.data ?? [])
      .filter((ruta) => {
        if (seen.has(ruta.destino)) return false;
        seen.add(ruta.destino);
        return true;
      })
      .slice(0, 3);
  })();

  return (
    <div>
      <section className="relative overflow-hidden bg-navy-950">
        <img
          src="/images/hero-mountains.webp"
          alt="Paisaje montañoso del oriente colombiano"
          className="absolute inset-0 h-full w-full object-cover opacity-70"
        />
        <div className="absolute inset-0 bg-gradient-to-r from-navy-950 via-navy-950/80 to-navy-950/20" />
        <img
          src="/images/hero-bus.svg"
          alt="Ilustración de un bus intermunicipal"
          className="pointer-events-none absolute bottom-16 right-2 hidden w-[46%] max-w-2xl drop-shadow-2xl xl:block"
        />

        <div className="relative mx-auto max-w-7xl px-4 pb-32 pt-16 sm:px-6 sm:pt-20 lg:pb-40 lg:pt-24">
          <div className="max-w-xl text-white">
            <p className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-slate-100">
              <BusIcon className="h-4 w-4 text-brand" />
              Oriente colombiano
            </p>
            <h1 className="text-balance mt-5 font-display text-4xl font-bold leading-[1.05] text-white sm:text-5xl lg:text-6xl">
              Tu próximo destino empieza aquí
            </h1>
            <p className="mt-5 max-w-md text-base leading-relaxed text-slate-200 sm:text-lg">
              Viaja de forma segura, cómoda y confiable por el oriente de
              Colombia con TransPamplona.
            </p>
            <div className="mt-7 flex flex-wrap gap-3 text-sm text-slate-200">
              <span className="inline-flex items-center gap-2">
                <ShieldCheckIcon className="h-4 w-4 text-brand" />
                Reserva por 10 minutos
              </span>
              <span className="inline-flex items-center gap-2">
                <SeatIcon className="h-4 w-4 text-brand" />
                Elige tu silla
              </span>
            </div>
            {assistantEnabled && (
              <Link to="/asistente" className="btn-secondary mt-6 min-h-[44px]">
                Usar el asistente de viajes
              </Link>
            )}
          </div>
        </div>
      </section>

      <div className="relative z-10 mx-auto -mt-20 max-w-6xl px-4 sm:px-6">
        <form
          onSubmit={handleSubmit(onSubmit)}
          className="grid gap-4 rounded-xl border border-line bg-white p-4 shadow-xl md:grid-cols-[1fr_1fr_1fr_auto] md:items-start md:p-5"
        >
          {(["origen", "destino"] as const).map((name) => (
            <div key={name}>
              <label htmlFor={name} className="label-field">
                {name === "origen" ? "Origen" : "Destino"}
              </label>
              <div className="relative">
                <MapPinIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-brand" />
                <input
                  id={name}
                  type="text"
                  className="input-field pl-10"
                  aria-invalid={Boolean(errors[name])}
                  aria-describedby={errors[name] ? `${name}-error` : undefined}
                  {...register(name)}
                />
              </div>
              {errors[name] && (
                <p id={`${name}-error`} className="field-error">{errors[name]?.message}</p>
              )}
            </div>
          ))}

          <div>
            <label htmlFor="fecha" className="label-field">
              Fecha
            </label>
            <div className="relative">
              <CalendarIcon className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-900" />
              <input
                id="fecha"
                type="date"
                className="input-field pl-10"
                {...register("fecha")}
              />
            </div>
          </div>

          <button type="submit" className="btn-primary h-[46px] whitespace-nowrap md:mt-[26px]">
            <SearchIcon className="h-4 w-4" />
            Buscar viajes
          </button>
        </form>
      </div>

      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20">
        <div className="text-center">
          <h2 className="section-title">Destinos más buscados</h2>
          <p className="section-subtitle">
            Tarifas base publicadas para nuestras rutas del oriente colombiano.
          </p>
        </div>

        {rutasQuery.isLoading && (
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3].map((item) => (
              <div key={item} className="h-64 animate-pulse rounded-xl bg-surface" />
            ))}
          </div>
        )}

        {rutasQuery.isError && (
          <p className="mx-auto mt-8 max-w-xl rounded-xl border border-line bg-surface p-4 text-center text-sm text-slate-600">
            {isPendingFeature(rutasQuery.error)
              ? "Las rutas destacadas aún no están disponibles."
              : "No fue posible cargar las rutas destacadas."}{" "}
            Puedes usar el buscador para consultar los viajes disponibles.
          </p>
        )}

        {featuredRoutes.length > 0 && (
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {featuredRoutes.map((ruta) => (
              <DestinationCard key={ruta.id_ruta} ruta={ruta} />
            ))}
          </div>
        )}
      </section>

      <section className="bg-surface py-16 sm:py-20">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="text-center">
            <h2 className="section-title">¿Cómo funciona?</h2>
            <p className="section-subtitle">
              Tres pasos para tu próximo viaje.
            </p>
          </div>

          <div className="mt-10 grid gap-8 md:grid-cols-3">
            {[
              {
                number: "01",
                icon: SearchIcon,
                title: "Busca tu viaje",
                text: "Escribe el origen y el destino y elige la fecha de tu viaje.",
              },
              {
                number: "02",
                icon: SeatIcon,
                title: "Elige tu silla",
                text: "Consulta la disponibilidad y selecciona tu asiento.",
              },
              {
                number: "03",
                icon: CardIcon,
                title: "Paga seguro",
                text: "Completa el pago simulado de esta entrega académica.",
              },
            ].map((step, index) => (
              <div key={step.number} className="relative flex flex-col items-center text-center">
                {index < 2 && (
                  <span
                    className="absolute left-[calc(50%+80px)] top-10 hidden text-slate-300 md:block"
                    aria-hidden="true"
                  >
                    <ArrowRightIcon className="h-7 w-7" />
                  </span>
                )}
                <span className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-xs font-bold text-navy-900 shadow-sm ring-1 ring-line">
                  {step.number}
                </span>
                <span className="mt-5 flex h-16 w-16 items-center justify-center rounded-full bg-navy-900 text-white">
                  <step.icon className="h-8 w-8" />
                </span>
                <h3 className="mt-5 font-display text-xl font-bold text-navy-900">
                  {step.title}
                </h3>
                <p className="mt-2 max-w-xs text-sm leading-relaxed text-slate-600">
                  {step.text}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-4 py-16 sm:px-6 sm:py-20">
        <div className="grid gap-5 md:grid-cols-3">
          {[
            {
              icon: RouteIcon,
              title: "Rutas del oriente",
              text: "Bucaramanga, Pamplona, Cúcuta y San Gil en un mismo lugar.",
            },
            {
              icon: ClockIcon,
              title: "Reserva con tiempo",
              text: "Tus sillas quedan apartadas durante 10 minutos mientras pagas.",
            },
            {
              icon: ShieldCheckIcon,
              title: "Compra transparente",
              text: "Consulta el precio y el reembolso antes de confirmar.",
            },
          ].map((item) => (
            <article key={item.title} className="card">
              <span className="flex h-11 w-11 items-center justify-center rounded-lg bg-brand-soft text-brand-dark">
                <item.icon className="h-6 w-6" />
              </span>
              <h3 className="mt-4 font-display text-lg font-bold text-navy-900">
                {item.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">
                {item.text}
              </p>
            </article>
          ))}
        </div>

        <div className="mt-12 flex flex-col items-start justify-between gap-5 rounded-2xl bg-navy-900 px-6 py-8 text-white sm:flex-row sm:items-center sm:px-10">
          <div>
            <h2 className="font-display text-2xl font-bold text-white">
              ¿Listo para tu próximo viaje?
            </h2>
            <p className="mt-2 text-sm text-slate-300">
              Consulta horarios y sillas disponibles.
            </p>
          </div>
          <Link to="/viajes" className="btn-primary shrink-0">
            Ver viajes disponibles
            <ArrowRightIcon className="h-4 w-4" />
          </Link>
        </div>
      </section>
    </div>
  );
}
