import { jsx as _jsx } from "react/jsx-runtime";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, setUnauthorizedHandler } from "../api/client";
const Ctx = createContext(null);
export function AuthProvider({ children }) {
    const [user, setUser] = useState(null);
    const [loading, setLoading] = useState(true);
    const qc = useQueryClient();
    useEffect(() => {
        setUnauthorizedHandler(() => {
            setUser(null);
            qc.clear();
        });
        api
            .get("/auth/me")
            .then((r) => setUser(r.user))
            .catch(() => setUser(null))
            .finally(() => setLoading(false));
    }, [qc]);
    const login = useCallback(async (login, password) => {
        const r = await api.post("/auth/login", { login, password });
        setUser(r.user);
    }, []);
    const logout = useCallback(async () => {
        try {
            await api.post("/auth/logout");
        }
        finally {
            setUser(null);
            qc.clear();
        }
    }, [qc]);
    const can = useCallback((...roles) => !!user && roles.includes(user.role), [user]);
    const value = useMemo(() => ({ user, loading, login, logout, can }), [user, loading, login, logout, can]);
    return _jsx(Ctx.Provider, { value: value, children: children });
}
export function useAuth() {
    const c = useContext(Ctx);
    if (!c)
        throw new Error("useAuth outside AuthProvider");
    return c;
}
