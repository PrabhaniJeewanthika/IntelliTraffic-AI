import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Shell } from "./components/Shell";
import { ApiError } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import { Register, SignIn } from "./pages/SignIn";
import "./index.css";

// Loaded when first opened, so owners never download the staff pages.
const Overview = lazy(() => import("./pages/Overview"));
const Review = lazy(() => import("./pages/Review"));
const Videos = lazy(() => import("./pages/Videos"));
const Fines = lazy(() => import("./pages/Fines"));
const FinePage = lazy(() => import("./pages/Fines").then((m) => ({ default: m.FinePage })));
const Pay = lazy(() => import("./pages/Pay"));
const Appeals = lazy(() => import("./pages/Appeals"));
const Vehicles = lazy(() => import("./pages/Vehicles"));
const Notifications = lazy(() => import("./pages/Notifications"));
const Users = lazy(() => import("./pages/Admin").then((m) => ({ default: m.Users })));
const Rules = lazy(() => import("./pages/Admin").then((m) => ({ default: m.Rules })));
const Cameras = lazy(() => import("./pages/Admin").then((m) => ({ default: m.Cameras })));
const Audit = lazy(() => import("./pages/Admin").then((m) => ({ default: m.Audit })));

const cache = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5000,
      // Asking again does not help when the server has refused the request.
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

/** This only decides what is shown. The API checks every request itself. */
function Pages() {
  const { user, ready } = useAuth();
  if (!ready) return null;
  if (!user) {
    return (
      <Routes>
        <Route path="/register" element={<Register />} />
        <Route path="*" element={<SignIn />} />
      </Routes>
    );
  }
  const owner = user.role === "OWNER";
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={owner ? <Fines /> : <Overview />} />
        <Route path="fines/:id" element={<FinePage />} />
        <Route path="vehicles" element={<Vehicles />} />
        {owner ? (
          <>
            <Route path="pay/:id" element={<Pay />} />
            <Route path="notifications" element={<Notifications />} />
          </>
        ) : (
          <>
            <Route path="fines" element={<Fines />} />
            <Route path="videos" element={<Videos />} />
          </>
        )}
        {user.role === "OFFICER" && (
          <>
            <Route path="review/:id?" element={<Review />} />
            <Route path="appeals" element={<Appeals />} />
          </>
        )}
        {user.role === "ADMIN" && (
          <>
            <Route path="users" element={<Users />} />
            <Route path="rules" element={<Rules />} />
            <Route path="cameras" element={<Cameras />} />
            <Route path="audit" element={<Audit />} />
          </>
        )}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <QueryClientProvider client={cache}>
      <BrowserRouter>
        <AuthProvider>
          <Pages />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
