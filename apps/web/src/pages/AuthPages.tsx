import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { apiFetch, ApiRequestError, setCsrfToken } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { MeResponse } from "../types/api";
import { Button, Card } from "../components/ui";

function AuthLayout({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-12 dark:bg-slate-950">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-lg bg-indigo-600 font-mono text-base font-bold text-white shadow-sm">
            RZ
          </div>
          <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
            {title}
          </h1>
          <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">{subtitle}</p>
        </div>
        <Card className="p-6">{children}</Card>
        <p className="flex items-center justify-center gap-1.5 text-[11px] text-slate-500">
          <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
          <span>Privacy-first repository intelligence. External AI is off by default.</span>
        </p>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { refreshAuth } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setPending(true);
    try {
      const res = await apiFetch<MeResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setCsrfToken(res.csrf_token);
      await refreshAuth();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout
      title="Sign in to Repozen"
      subtitle="Understand your code. Find risk. Fix with confidence."
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {error && (
          <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-600 dark:text-rose-300" role="alert">
            {error}
          </div>
        )}
        <div>
          <label htmlFor="login-email" className="mb-1 block text-xs font-medium">
            Email address
          </label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <div>
          <div className="mb-1 flex items-center justify-between">
            <label htmlFor="login-password" className="text-xs font-medium">
              Password
            </label>
            <Link to="/reset-password" className="text-xs text-indigo-600 hover:underline dark:text-indigo-400">
              Forgot password?
            </Link>
          </div>
          <input
            id="login-password"
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Signing in..." : "Sign in"}
        </Button>
      </form>
      <p className="mt-4 text-center text-xs text-slate-600 dark:text-slate-400">
        Need an account?{" "}
        <Link to="/register" className="font-medium text-indigo-600 hover:underline dark:text-indigo-400">
          Create account &amp; workspace
        </Link>
      </p>
    </AuthLayout>
  );
}

export function RegisterPage() {
  const { refreshAuth } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [workspaceName, setWorkspaceName] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setPending(true);
    try {
      const res = await apiFetch<MeResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          name,
          email,
          password,
          workspace_name: workspaceName || undefined,
        }),
      });
      setCsrfToken(res.csrf_token);
      await refreshAuth();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout
      title="Create your Repozen account"
      subtitle="Set up your personal workspace in seconds."
    >
      <form onSubmit={onSubmit} className="space-y-3.5">
        {error && (
          <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-600 dark:text-rose-300" role="alert">
            {error}
          </div>
        )}
        <div>
          <label htmlFor="reg-name" className="mb-1 block text-xs font-medium">
            Full name
          </label>
          <input
            id="reg-name"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <div>
          <label htmlFor="reg-email" className="mb-1 block text-xs font-medium">
            Email address
          </label>
          <input
            id="reg-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <div>
          <label htmlFor="reg-password" className="mb-1 block text-xs font-medium">
            Password (min 10 characters)
          </label>
          <input
            id="reg-password"
            type="password"
            required
            minLength={10}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <div>
          <label htmlFor="reg-workspace" className="mb-1 block text-xs font-medium">
            Initial workspace name
          </label>
          <input
            id="reg-workspace"
            value={workspaceName}
            onChange={(e) => setWorkspaceName(e.target.value)}
            placeholder="e.g. Core Engineering"
            className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
        </div>
        <Button type="submit" className="w-full" disabled={pending}>
          {pending ? "Creating workspace..." : "Create account"}
        </Button>
      </form>
      <p className="mt-4 text-center text-xs text-slate-600 dark:text-slate-400">
        Already registered?{" "}
        <Link to="/login" className="font-medium text-indigo-600 hover:underline dark:text-indigo-400">
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const initialToken = params.get("token") || "";
  const [email, setEmail] = useState("");
  const [token, setToken] = useState(initialToken);
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [devToken, setDevToken] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (initialToken) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
  }, [initialToken]);

  async function requestReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    try {
      const res = await apiFetch<{ message: string; reset_token?: string }>(
        "/auth/password-reset/request",
        { method: "POST", body: JSON.stringify({ email }) },
      );
      setMessage(res.message);
      if (res.reset_token) {
        setDevToken(res.reset_token);
        setToken(res.reset_token);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to request reset");
    }
  }

  async function confirmReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    try {
      const res = await apiFetch<{ message: string }>("/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, password }),
      });
      setMessage(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset password");
    }
  }

  return (
    <AuthLayout title="Reset your password" subtitle="Request a reset token or confirm a new password.">
      <div className="space-y-5">
        {error && (
          <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-500">
            {error}
          </div>
        )}
        {message && (
          <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-emerald-700 dark:text-emerald-300">
            <p>{message}</p>
            {devToken && (
              <p className="mt-1 font-mono text-[11px] break-all">
                Dev reset token: {devToken}
              </p>
            )}
          </div>
        )}
        {!token ? (
          <form onSubmit={requestReset} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Account email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </div>
            <Button type="submit" className="w-full">
              Send reset link
            </Button>
          </form>
        ) : (
          <form onSubmit={confirmReset} className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Reset token</label>
              <input
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">New password (min 10 chars)</label>
              <input
                type="password"
                required
                minLength={10}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              />
            </div>
            <Button type="submit" className="w-full">
              Update password
            </Button>
          </form>
        )}
        <p className="text-center text-xs">
          <Link to="/login" className="text-indigo-600 hover:underline dark:text-indigo-400">
            Back to sign in
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}

export function AcceptInvitePage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token") || "";
  const [preview, setPreview] = useState<{ workspace_name: string; email: string; role: string } | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (token) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
  }, [token]);

  useEffect(() => {
    if (!token) return;
    apiFetch<{ workspace_name: string; email: string; role: string }>(
      `/invitations/preview?token=${encodeURIComponent(token)}`,
    )
      .then(setPreview)
      .catch((err) => {
        setError(err instanceof ApiRequestError ? err.message : "Invalid invitation");
      });
  }, [token]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiFetch("/invitations/accept", {
        method: "POST",
        body: JSON.stringify({ token, name, password: password || undefined }),
      });
      setDone(true);
      setTimeout(() => navigate("/login"), 1200);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not accept invitation");
    }
  }

  return (
    <AuthLayout
      title="Workspace invitation"
      subtitle={
        preview
          ? `Join ${preview.workspace_name} as ${preview.role}`
          : "Verify your invitation token"
      }
    >
      {error && (
        <div className="mb-3 rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-500">
          {error}
        </div>
      )}
      {done ? (
        <p className="text-sm text-emerald-500">Invitation accepted! Redirecting to sign in...</p>
      ) : (
        <form onSubmit={onSubmit} className="space-y-3">
          {preview && (
            <p className="text-xs text-slate-500">
              Invited email: <strong>{preview.email}</strong>
            </p>
          )}
          <div>
            <label className="mb-1 block text-xs font-medium">Your name</label>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">
              Password (required for new accounts)
            </label>
            <input
              type="password"
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <Button type="submit" className="w-full" disabled={!token}>
            Accept invitation
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
