import { jsx as _jsx, jsxs as _jsxs } from "react/jsx-runtime";
import { useState } from "react";
import { useAuth } from "../lib/auth";
import { Button, ErrorBox, Field, Input } from "../components/ui";
export default function Login() {
    const { login } = useAuth();
    const [id, setId] = useState("");
    const [pw, setPw] = useState("");
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState(null);
    const submit = async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
            await login(id.trim(), pw);
        }
        catch (err) {
            setError(err);
            setPw("");
        }
        finally {
            setBusy(false);
        }
    };
    return (_jsx("div", { className: "flex min-h-full items-center justify-center p-4", children: _jsxs("form", { onSubmit: submit, className: "panel w-full max-w-sm p-6 shadow-sm", children: [_jsxs("div", { className: "mb-6 flex items-center gap-3", children: [_jsx("img", { src: "/favicon.svg", alt: "", className: "h-10 w-10" }), _jsxs("div", { children: [_jsx("h1", { className: "text-lg font-semibold", children: "Queen Wash" }), _jsx("p", { className: "muted text-sm", children: "Sign in to continue" })] })] }), _jsxs("div", { className: "flex flex-col gap-4", children: [_jsx(Field, { label: "Email or mobile number", children: _jsx(Input, { value: id, onChange: (e) => setId(e.target.value), autoComplete: "username", autoFocus: true, required: true, className: "h-12 text-base" }) }), _jsx(Field, { label: "Password", children: _jsx(Input, { type: "password", value: pw, onChange: (e) => setPw(e.target.value), autoComplete: "current-password", required: true, className: "h-12 text-base" }) }), _jsx(ErrorBox, { error: error }), _jsx(Button, { type: "submit", variant: "primary", size: "lg", loading: busy, children: "Sign in" })] })] }) }));
}
