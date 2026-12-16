import { useState, type FormEvent } from "react";
import { useAuth } from "../lib/auth";
import { Button, ErrorBox, Field, Input } from "../components/ui";

export default function Login() {
  const { login } = useAuth();
  const [id, setId] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(id.trim(), pw);
    } catch (err) {
      setError(err);
      setPw("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <form onSubmit={submit} className="panel w-full max-w-sm p-6 shadow-sm">
        <div className="mb-6 flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="h-10 w-10" />
          <div>
            <h1 className="text-lg font-semibold">Queen Wash</h1>
            <p className="muted text-sm">Sign in to continue</p>
          </div>
        </div>
        <div className="flex flex-col gap-4">
          <Field label="Email or mobile number">
            <Input value={id} onChange={(e) => setId(e.target.value)} autoComplete="username" autoFocus required className="h-12 text-base" />
          </Field>
          <Field label="Password">
            <Input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required className="h-12 text-base" />
          </Field>
          <ErrorBox error={error} />
          <Button type="submit" variant="primary" size="lg" loading={busy}>
            Sign in
          </Button>
        </div>
      </form>
    </div>
  );
}
