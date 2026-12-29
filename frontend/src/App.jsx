import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import AdminDashboard, { DashboardOverview } from "./features/admin/AdminDashboard";
import AdminLogin from "./features/admin/AdminLogin";
import Books from "./features/admin/Books";
import Storefront from "./features/storefront/Storefront";

function SessionLoading() {
  return <p role="status">Checking your session…</p>;
}

function RequireAuth({ children }) {
  const { authenticated, checking } = useAuth();
  if (checking) return <SessionLoading />;
  return authenticated ? children : <Navigate to="/adminmeadi/login" replace />;
}

function GuestOnly({ children }) {
  const { authenticated, checking } = useAuth();
  if (checking) return <SessionLoading />;
  return authenticated ? <Navigate to="/adminmeadi" replace /> : children;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Storefront />} />
        <Route
          path="/adminmeadi"
          element={
            <RequireAuth>
              <AdminDashboard />
            </RequireAuth>
          }
        >
          <Route index element={<DashboardOverview />} />
          <Route path="books" element={<Books />} />
        </Route>
        <Route
          path="/adminmeadi/login"
          element={
            <GuestOnly>
              <AdminLogin />
            </GuestOnly>
          }
        />
      </Routes>
    </BrowserRouter>
  );
}
