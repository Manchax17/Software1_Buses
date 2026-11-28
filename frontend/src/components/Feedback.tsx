import type { ReactNode } from "react";

import { AlertTriangleIcon } from "./Icons";

export function LoadingState({ message = "Cargando…" }: { message?: string }) {
  return (
    <div
      className="flex items-center gap-3 rounded-xl border border-line bg-white p-5 text-sm text-slate-600 shadow-sm"
      role="status"
    >
      <span
        className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-brand"
        aria-hidden="true"
      />
      {message}
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div
      className="flex gap-3 rounded-xl border border-red-200 bg-red-50 p-5 text-sm text-red-800"
      role="alert"
    >
      <AlertTriangleIcon className="mt-0.5 h-5 w-5 shrink-0" />
      <div>
        <p className="font-semibold">No fue posible completar la operación</p>
        <p className="mt-1">{message}</p>
      </div>
    </div>
  );
}

export function PendingNotice({ message }: { message: string }) {
  return (
    <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" role="status">
      {message}
    </p>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-line bg-white p-6 text-sm text-slate-600">
      {children}
    </div>
  );
}
