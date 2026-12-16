import { jsx as _jsx, Fragment as _Fragment, jsxs as _jsxs } from "react/jsx-runtime";
import { Navigate, Route, Routes } from "react-router";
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
function Guard({ roles, children }) {
    const { user } = useAuth();
    if (!user)
        return _jsx(Navigate, { to: "/login", replace: true });
    if (!roles.includes(user.role))
        return _jsx(Navigate, { to: homeFor(user.role), replace: true });
    return _jsx(_Fragment, { children: children });
}
const ALL = ["OWNER", "COUNTER", "BAY"];
const STAFF = ["OWNER", "COUNTER"];
const OWNER = ["OWNER"];
export default function App() {
    const { user, loading } = useAuth();
    if (loading)
        return _jsx(Spinner, { label: "Starting\u2026" });
    return (_jsxs(Routes, { children: [_jsx(Route, { path: "/login", element: user ? _jsx(Navigate, { to: homeFor(user.role), replace: true }) : _jsx(Login, {}) }), _jsxs(Route, { element: user ? _jsx(Layout, {}) : _jsx(Navigate, { to: "/login", replace: true }), children: [_jsx(Route, { index: true, element: _jsx(Navigate, { to: user ? homeFor(user.role) : "/login", replace: true }) }), _jsx(Route, { path: "dashboard", element: _jsx(Guard, { roles: OWNER, children: _jsx(Dashboard, {}) }) }), _jsx(Route, { path: "board", element: _jsx(Guard, { roles: ALL, children: _jsx(Board, {}) }) }), _jsx(Route, { path: "visits", element: _jsx(Guard, { roles: ALL, children: _jsx(Visits, {}) }) }), _jsx(Route, { path: "visits/:id", element: _jsx(Guard, { roles: ALL, children: _jsx(VisitDetail, {}) }) }), _jsx(Route, { path: "review", element: _jsx(Guard, { roles: ALL, children: _jsx(Review, {}) }) }), _jsx(Route, { path: "recognition", element: _jsx(Guard, { roles: STAFF, children: _jsx(Recognition, {}) }) }), _jsx(Route, { path: "recognition/jobs/:id", element: _jsx(Guard, { roles: STAFF, children: _jsx(JobPage, {}) }) }), _jsx(Route, { path: "sources", element: _jsx(Guard, { roles: ALL, children: _jsx(Sources, {}) }) }), _jsx(Route, { path: "customers", element: _jsx(Guard, { roles: STAFF, children: _jsx(Customers, {}) }) }), _jsx(Route, { path: "customers/:id", element: _jsx(Guard, { roles: STAFF, children: _jsx(CustomerPage, {}) }) }), _jsx(Route, { path: "vehicles", element: _jsx(Guard, { roles: ALL, children: _jsx(Vehicles, {}) }) }), _jsx(Route, { path: "vehicles/:id", element: _jsx(Guard, { roles: ALL, children: _jsx(VehiclePage, {}) }) }), _jsx(Route, { path: "billing", element: _jsx(Guard, { roles: STAFF, children: _jsx(Billing, {}) }) }), _jsx(Route, { path: "billing/:id", element: _jsx(Guard, { roles: STAFF, children: _jsx(BillPage, {}) }) }), _jsx(Route, { path: "notifications", element: _jsx(Guard, { roles: STAFF, children: _jsx(Notifications, {}) }) }), _jsx(Route, { path: "analytics", element: _jsx(Guard, { roles: OWNER, children: _jsx(Analytics, {}) }) }), _jsx(Route, { path: "settings", element: _jsx(Guard, { roles: OWNER, children: _jsx(Settings, {}) }) }), _jsx(Route, { path: "health", element: _jsx(Guard, { roles: OWNER, children: _jsx(Health, {}) }) }), _jsx(Route, { path: "*", element: _jsx(Navigate, { to: "/", replace: true }) })] })] }));
}
