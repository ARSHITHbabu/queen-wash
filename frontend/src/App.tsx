import { Navigate, Route, Routes } from "react-router";
import type { ReactNode } from "react";
import type { Role } from "./api/types";
import Layout, { homeFor } from "./components/Layout";
import { Spinner } from "./components/ui";
import { useAuth } from "./lib/auth";
import Analytics from "./pages/Analytics";
import Billing, { BillPage } from "./pages/Billing";
import Board from "./pages/Board";
import Customers, { CustomerPage } from "./pages/Customers";
import Dashboard from "./pages/Dashboard";
import Health from "./pages/Health";
import Login from "./pages/Login";
import Notifications from "./pages/Notifications";
import Recognition, { JobPage } from "./pages/Recognition";
import Review from "./pages/Review";
import Settings from "./pages/Settings";
import Sources from "./pages/Sources";
import Vehicles, { VehiclePage } from "./pages/Vehicles";
import VisitDetail from "./pages/VisitDetail";
import Visits from "./pages/Visits";

function Guard({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}

const ALL: Role[] = ["OWNER", "COUNTER", "BAY"];
const STAFF: Role[] = ["OWNER", "COUNTER"];
const OWNER: Role[] = ["OWNER"];

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner label="Starting…" />;
  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to={homeFor(user.role)} replace /> : <Login />} />
      <Route element={user ? <Layout /> : <Navigate to="/login" replace />}>
        <Route index element={<Navigate to={user ? homeFor(user.role) : "/login"} replace />} />
        <Route path="dashboard" element={<Guard roles={OWNER}><Dashboard /></Guard>} />
        <Route path="board" element={<Guard roles={ALL}><Board /></Guard>} />
        <Route path="visits" element={<Guard roles={ALL}><Visits /></Guard>} />
        <Route path="visits/:id" element={<Guard roles={ALL}><VisitDetail /></Guard>} />
        <Route path="review" element={<Guard roles={ALL}><Review /></Guard>} />
        <Route path="recognition" element={<Guard roles={STAFF}><Recognition /></Guard>} />
        <Route path="recognition/jobs/:id" element={<Guard roles={STAFF}><JobPage /></Guard>} />
        <Route path="sources" element={<Guard roles={ALL}><Sources /></Guard>} />
        <Route path="customers" element={<Guard roles={STAFF}><Customers /></Guard>} />
        <Route path="customers/:id" element={<Guard roles={STAFF}><CustomerPage /></Guard>} />
        <Route path="vehicles" element={<Guard roles={ALL}><Vehicles /></Guard>} />
        <Route path="vehicles/:id" element={<Guard roles={ALL}><VehiclePage /></Guard>} />
        <Route path="billing" element={<Guard roles={STAFF}><Billing /></Guard>} />
        <Route path="billing/:id" element={<Guard roles={STAFF}><BillPage /></Guard>} />
        <Route path="notifications" element={<Guard roles={STAFF}><Notifications /></Guard>} />
        <Route path="analytics" element={<Guard roles={OWNER}><Analytics /></Guard>} />
        <Route path="settings" element={<Guard roles={OWNER}><Settings /></Guard>} />
        <Route path="health" element={<Guard roles={OWNER}><Health /></Guard>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
