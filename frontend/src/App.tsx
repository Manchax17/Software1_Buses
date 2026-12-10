import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import { AdminLayout } from "./components/AdminLayout";
import { AuthLayout } from "./components/AuthLayout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { PublicLayout } from "./components/PublicLayout";
import { assistantEnabled } from "./lib/assistant";
import { SessionExpiredNotice, SessionExpiredRedirect } from "./lib/auth";

const AssistantPage = lazy(() =>
  import("./pages/AssistantPage").then((module) => ({ default: module.AssistantPage })),
);

const AdminIncidentsPage = lazy(() =>
  import("./pages/AdminIncidentsPage").then((module) => ({
    default: module.AdminIncidentsPage,
  })),
);
const AdminResourcesPage = lazy(() =>
  import("./pages/AdminResourcesPage").then((module) => ({
    default: module.AdminResourcesPage,
  })),
);
const AdminTripManifestPage = lazy(() =>
  import("./pages/AdminTripManifestPage").then((module) => ({
    default: module.AdminTripManifestPage,
  })),
);
const AdminTripsPage = lazy(() =>
  import("./pages/AdminTripsPage").then((module) => ({
    default: module.AdminTripsPage,
  })),
);
const HomePage = lazy(() =>
  import("./pages/HomePage").then((module) => ({ default: module.HomePage })),
);
const LoginPage = lazy(() =>
  import("./pages/LoginPage").then((module) => ({ default: module.LoginPage })),
);
const MyTicketsPage = lazy(() =>
  import("./pages/MyTicketsPage").then((module) => ({
    default: module.MyTicketsPage,
  })),
);
const NotFoundPage = lazy(() =>
  import("./pages/NotFoundPage").then((module) => ({
    default: module.NotFoundPage,
  })),
);
const PurchasePage = lazy(() =>
  import("./pages/PurchasePage").then((module) => ({
    default: module.PurchasePage,
  })),
);
const PurchaseResultPage = lazy(() =>
  import("./pages/PurchaseResultPage").then((module) => ({
    default: module.PurchaseResultPage,
  })),
);
const ProfilePage = lazy(() =>
  import("./pages/ProfilePage").then((module) => ({
    default: module.ProfilePage,
  })),
);
const RecoverPage = lazy(() =>
  import("./pages/RecoverPage").then((module) => ({
    default: module.RecoverPage,
  })),
);
const RegisterPage = lazy(() =>
  import("./pages/RegisterPage").then((module) => ({
    default: module.RegisterPage,
  })),
);
const TripDetailPage = lazy(() =>
  import("./pages/TripDetailPage").then((module) => ({
    default: module.TripDetailPage,
  })),
);
const TripsPage = lazy(() =>
  import("./pages/TripsPage").then((module) => ({ default: module.TripsPage })),
);

function RouteFallback() {
  return (
    <div className="flex min-h-[40vh] items-center justify-center px-4">
      <div
        className="flex items-center gap-3 rounded-xl border border-line bg-white px-5 py-4 text-sm text-slate-600 shadow-sm"
        role="status"
      >
        <span
          className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-brand"
          aria-hidden="true"
        />
        Cargando…
      </div>
    </div>
  );
}

export function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <SessionExpiredRedirect />
      <Routes>
        <Route element={<PublicLayout />}>
          <Route index element={<HomePage />} />
          <Route path="viajes" element={<TripsPage />} />
          <Route path="viajes/:id" element={<TripDetailPage />} />
          {assistantEnabled && <Route path="asistente" element={<AssistantPage />} />}

          <Route element={<ProtectedRoute />}>
            <Route path="compra" element={<PurchasePage />} />
            <Route path="compra/resultado" element={<PurchaseResultPage />} />
            <Route path="compra/resultado/:idCompra" element={<PurchaseResultPage />} />
            <Route path="mis-tiquetes" element={<MyTicketsPage />} />
            <Route path="perfil" element={<ProfilePage />} />
          </Route>

          <Route path="*" element={<NotFoundPage />} />
        </Route>

        <Route element={<AuthLayout />}>
          <Route
            path="ingresar"
            element={
              <>
                <SessionExpiredNotice />
                <LoginPage />
              </>
            }
          />
          <Route path="registro" element={<RegisterPage />} />
          <Route path="recuperar" element={<RecoverPage />} />
        </Route>

        <Route element={<ProtectedRoute adminOnly />}>
          <Route element={<AdminLayout />}>
            <Route path="admin/recursos" element={<AdminResourcesPage />} />
            <Route
              path="admin/rutas"
              element={<Navigate to="/admin/recursos" replace />}
            />
            <Route path="admin/viajes" element={<AdminTripsPage />} />
            <Route
              path="admin/incidencias-financieras"
              element={<AdminIncidentsPage />}
            />
            <Route
              path="admin/viajes/:viajeId/pasajeros"
              element={<AdminTripManifestPage />}
            />
          </Route>
        </Route>
      </Routes>
    </Suspense>
  );
}
