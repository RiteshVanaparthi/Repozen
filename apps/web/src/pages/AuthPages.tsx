import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  FileSearch,
  Lock,
  Moon,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { apiFetch, ApiRequestError, setCsrfToken } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { MeResponse } from "../types/api";
import { AlertBanner, Button, FormField, GlassPanel, Input } from "../components/ui";

const TRUST_POINTS = [
  {
    icon: <ShieldCheck className="h-4 w-4 text-[var(--success-text)]" aria-hidden="true" />,
    title: "Script-free repository ingestion",
    description:
      "ZIP archives and GitHub tarballs are validated and indexed statically — no build scripts or Git hooks ever execute.",
  },
  {
    icon: <Lock className="h-4 w-4 text-[var(--cyan-text)]" aria-hidden="true" />,
    title: "Privacy-first AI controls",
    description:
      "External AI is off by default. Preview redacted outbound payloads locally before anything leaves the deployment.",
  },
  {
    icon: <FileSearch className="h-4 w-4 text-[var(--accent-text)]" aria-hidden="true" />,
    title: "Verified scanner provenance",
    description:
      "Every finding and export tracks scanner versions, commit SHAs, coverage warnings, and masked secret evidence.",
  },
];

function PasswordInput({
  id,
  value,
  onChange,
  autoComplete,
  required,
  minLength,
  placeholder,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete?: string;
  required?: boolean;
  minLength?: number;
  placeholder?: string;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <Input
        id={id}
        type={visible ? "text" : "password"}
        required={required}
        minLength={minLength}
        autoComplete={autoComplete}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="pr-9"
      />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        aria-label={visible ? "Hide input value" : "Show input value"}
        title={visible ? "Hide" : "Show"}
        className="absolute inset-y-0 right-1 flex cursor-pointer items-center justify-center rounded-lg px-2 text-[var(--text-faint)] transition-colors hover:text-[var(--text-primary)]"
      >
        {visible ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
      </button>
    </div>
  );
}

function SecurityPipelineDiagram() {
  const stages = [
    { x: 18, label: "INGEST", sub: "ZIP / Tarball", color: "var(--accent-bright)" },
    { x: 132, label: "INDEX", sub: "AST & Graph", color: "var(--cyan)" },
    { x: 246, label: "SCAN", sub: "OSV / Rules", color: "var(--accent-bright)" },
    { x: 360, label: "VERIFY", sub: "Provenance", color: "var(--success)" },
  ];
  return (
    <div className="rz-glass-subtle overflow-hidden rounded-[14px] p-4">
      <div className="mb-2 flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--text-faint)]">
        <span>Static Security Pipeline</span>
        <span className="inline-flex items-center gap-1 text-[var(--success-text)]">
          <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
          Zero code execution
        </span>
      </div>
      <svg
        viewBox="0 0 472 78"
        className="block h-auto w-full"
        role="img"
        aria-label="Repozen static pipeline: Ingest, Index, Scan, Verify"
      >
        <defs>
          <linearGradient id="rzPipeStroke" x1="0" y1="0" x2="472" y2="0" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="var(--accent-bright)" stopOpacity="0.8" />
            <stop offset="50%" stopColor="var(--cyan)" stopOpacity="0.9" />
            <stop offset="100%" stopColor="var(--success)" stopOpacity="0.8" />
          </linearGradient>
        </defs>
        <line
          x1="56"
          y1="30"
          x2="416"
          y2="30"
          stroke="url(#rzPipeStroke)"
          strokeWidth="1.5"
          strokeDasharray="4 4"
        />
        {stages.map((st, idx) => (
          <g key={st.label} transform={`translate(${st.x}, 8)`}>
            <rect
              width="94"
              height="60"
              rx="10"
              fill="var(--bg-surface)"
              fillOpacity="0.86"
              stroke={idx === 1 ? "var(--cyan-border)" : "var(--border-default)"}
              strokeWidth="1"
            />
            <circle cx="47" cy="20" r="5" fill={st.color} fillOpacity="0.22" />
            <circle cx="47" cy="20" r="2.5" fill={st.color} />
            <text
              x="47"
              y="38"
              textAnchor="middle"
              fontSize="10"
              fontWeight="700"
              letterSpacing="1"
              fill="var(--text-primary)"
              fontFamily="ui-sans-serif, system-ui, sans-serif"
            >
              {st.label}
            </text>
            <text
              x="47"
              y="51"
              textAnchor="middle"
              fontSize="8.5"
              fill="var(--text-muted)"
              fontFamily="ui-monospace, Menlo, Consolas, monospace"
            >
              {st.sub}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
}) {
  const { theme, toggleTheme } = useAuth();

  return (
    <div className="rz-atmosphere grid min-h-screen text-[var(--text-primary)] lg:grid-cols-12">
      {/* Left Brand & Architecture Panel (desktop) */}
      <aside className="relative hidden overflow-hidden border-r border-[var(--border-subtle)] lg:col-span-6 lg:flex lg:flex-col lg:justify-between lg:p-12 xl:p-16">
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -top-24 -left-24 h-96 w-96 rounded-full opacity-25 blur-3xl"
          style={{ background: "radial-gradient(circle, var(--accent-bright) 0%, transparent 70%)" }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute right-0 bottom-0 h-80 w-80 rounded-full opacity-20 blur-3xl"
          style={{ background: "radial-gradient(circle, var(--cyan) 0%, transparent 70%)" }}
        />

        <div className="relative flex items-center gap-3">
          <span className="relative">
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -inset-1 rounded-2xl opacity-50 blur-md"
              style={{
                background: "linear-gradient(135deg, var(--accent-bright), var(--cyan))",
              }}
            />
            <img
              src="/repozen-mark.svg"
              alt=""
              aria-hidden="true"
              className="relative h-9 w-9 rounded-[11px]"
            />
          </span>
          <div>
            <div className="text-[16px] font-semibold tracking-[-0.025em] text-[var(--text-primary)]">
              Repozen
            </div>
            <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[var(--text-faint)]">
              Repository Security
            </div>
          </div>
        </div>

        <div className="relative my-10 max-w-lg space-y-7">
          <div className="space-y-3">
            <div className="rz-eyebrow text-[var(--cyan-text)]">
              Developer Security Intelligence
            </div>
            <h2 className="text-[30px] font-semibold leading-[1.12] tracking-[-0.035em] text-[var(--text-primary)] xl:text-[36px]">
              Understand code.
              <br />
              Find risk.{" "}
              <span
                className="bg-clip-text text-transparent"
                style={{
                  backgroundImage:
                    "linear-gradient(110deg, var(--accent-bright) 0%, var(--cyan) 100%)",
                }}
              >
                Fix with confidence.
              </span>
            </h2>
            <p className="max-w-md text-[13.5px] leading-relaxed text-[var(--text-secondary)]">
              Codebase intelligence, dependency graphs, secret detection, and verifiable
              remediation engineered for security-conscious teams.
            </p>
          </div>

          <SecurityPipelineDiagram />

          <ul className="space-y-3">
            {TRUST_POINTS.map((point) => (
              <li
                key={point.title}
                className="rz-glass-subtle flex items-start gap-3.5 rounded-[12px] p-3.5"
              >
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)]/80">
                  {point.icon}
                </span>
                <div>
                  <h3 className="text-[13px] font-semibold text-[var(--text-primary)]">
                    {point.title}
                  </h3>
                  <p className="mt-0.5 text-xs leading-relaxed text-[var(--text-muted)]">
                    {point.description}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="relative flex flex-wrap items-center gap-3 text-[11px] font-mono text-[var(--text-faint)]">
          <span>FastAPI</span>
          <span aria-hidden="true">·</span>
          <span>PostgreSQL</span>
          <span aria-hidden="true">·</span>
          <span>Redis / RQ</span>
          <span aria-hidden="true">·</span>
          <span>React 19</span>
        </div>
      </aside>

      {/* Right Liquid-Glass Auth Form Panel */}
      <main className="relative flex flex-col justify-center px-4 py-12 sm:px-8 lg:col-span-6">
        <button
          type="button"
          onClick={toggleTheme}
          aria-label="Toggle color theme"
          className="rz-glass-subtle absolute top-5 right-5 inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full px-3 text-xs font-medium text-[var(--text-secondary)] transition-colors hover:border-[var(--accent-border)] hover:text-[var(--text-primary)]"
        >
          {theme === "dark" ? (
            <Sun className="h-3.5 w-3.5 text-[var(--warning-text)]" />
          ) : (
            <Moon className="h-3.5 w-3.5 text-[var(--accent-text)]" />
          )}
          <span>{theme === "dark" ? "Light" : "Dark"}</span>
        </button>

        <div className="rz-scale-in mx-auto w-full max-w-[420px] space-y-5">
          <div className="space-y-2 text-center lg:text-left">
            <img
              src="/repozen-mark.svg"
              alt=""
              aria-hidden="true"
              className="mx-auto mb-3 h-11 w-11 rounded-[13px] shadow-[var(--shadow-md)] lg:hidden"
            />
            <div className="rz-eyebrow lg:hidden">Repository Security</div>
            <h1 className="text-[24px] font-semibold tracking-[-0.03em] text-[var(--text-primary)]">
              {title}
            </h1>
            <p className="text-[13px] text-[var(--text-muted)]">{subtitle}</p>
          </div>

          <GlassPanel variant="modal" rim>
            <div className="p-6 sm:p-7">{children}</div>
          </GlassPanel>

          <p className="flex items-center justify-center gap-1.5 text-[11px] text-[var(--text-faint)] lg:justify-start">
            <ShieldCheck
              className="h-3.5 w-3.5 shrink-0 text-[var(--success-text)]"
              aria-hidden="true"
            />
            <span>Privacy-first repository intelligence. External AI is off by default.</span>
          </p>
        </div>
      </main>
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
      subtitle="Access workspace repositories, findings, and scan reports."
    >
      <form onSubmit={onSubmit} className="space-y-4">
        {error && <AlertBanner tone="danger">{error}</AlertBanner>}
        <FormField label="Email address" htmlFor="login-email">
          <Input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="name@company.com"
          />
        </FormField>
        <FormField
          label="Password"
          htmlFor="login-password"
          labelAction={
            <Link
              to="/reset-password"
              className="text-[11px] font-medium text-[var(--accent-text)] hover:underline"
            >
              Forgot password?
            </Link>
          }
        >
          <PasswordInput
            id="login-password"
            required
            autoComplete="current-password"
            value={password}
            onChange={setPassword}
          />
        </FormField>
        <Button type="submit" className="w-full" loading={pending}>
          {pending ? "Signing in..." : "Sign in"}
        </Button>
      </form>
      <p className="mt-5 border-t border-[var(--border-subtle)] pt-4 text-center text-xs text-[var(--text-muted)]">
        Need an account?{" "}
        <Link
          to="/register"
          className="font-medium text-[var(--accent-text)] hover:underline"
        >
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
      title="Create a Repozen account"
      subtitle="Set up an isolated workspace in seconds."
    >
      <form onSubmit={onSubmit} className="space-y-3.5">
        {error && <AlertBanner tone="danger">{error}</AlertBanner>}
        <FormField label="Full name" htmlFor="reg-name">
          <Input
            id="reg-name"
            required
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Alex Rivera"
          />
        </FormField>
        <FormField label="Email address" htmlFor="reg-email">
          <Input
            id="reg-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="alex@company.com"
          />
        </FormField>
        <FormField label="Password (min 10 characters)" htmlFor="reg-password">
          <PasswordInput
            id="reg-password"
            required
            minLength={10}
            autoComplete="new-password"
            value={password}
            onChange={setPassword}
          />
        </FormField>
        <FormField
          label="Initial workspace name"
          htmlFor="reg-workspace"
          hint="Optional — defaults to a personal workspace."
        >
          <Input
            id="reg-workspace"
            value={workspaceName}
            onChange={(e) => setWorkspaceName(e.target.value)}
            placeholder="e.g. Core Engineering"
          />
        </FormField>
        <Button type="submit" className="w-full" loading={pending}>
          {pending ? "Creating workspace..." : "Create account"}
        </Button>
      </form>
      <p className="mt-5 border-t border-[var(--border-subtle)] pt-4 text-center text-xs text-[var(--text-muted)]">
        Already registered?{" "}
        <Link to="/login" className="font-medium text-[var(--accent-text)] hover:underline">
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
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (initialToken) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
  }, [initialToken]);

  async function requestReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setPending(true);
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
    } finally {
      setPending(false);
    }
  }

  async function confirmReset(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setMessage("");
    setPending(true);
    try {
      const res = await apiFetch<{ message: string }>("/auth/password-reset/confirm", {
        method: "POST",
        body: JSON.stringify({ token, password }),
      });
      setMessage(res.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset password");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout
      title="Reset password"
      subtitle="Request a reset link or confirm a new password with a reset token."
    >
      <div className="space-y-4">
        {error && <AlertBanner tone="danger">{error}</AlertBanner>}
        {message && (
          <AlertBanner tone="success">
            <p>{message}</p>
            {devToken && (
              <p className="mt-1 break-all font-mono text-[11px]">
                Dev reset token: {devToken}
              </p>
            )}
          </AlertBanner>
        )}
        {!token ? (
          <form onSubmit={requestReset} className="space-y-4">
            <FormField label="Account email" htmlFor="reset-email">
              <Input
                id="reset-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
              />
            </FormField>
            <Button type="submit" className="w-full" loading={pending}>
              Send reset link
            </Button>
          </form>
        ) : (
          <form onSubmit={confirmReset} className="space-y-4">
            <FormField label="Reset token" htmlFor="reset-token">
              <Input
                id="reset-token"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                className="font-mono text-xs"
              />
            </FormField>
            <FormField label="New password (min 10 chars)" htmlFor="reset-new-pw">
              <PasswordInput
                id="reset-new-pw"
                required
                minLength={10}
                value={password}
                onChange={setPassword}
              />
            </FormField>
            <Button type="submit" className="w-full" loading={pending}>
              Update password
            </Button>
          </form>
        )}
        <p className="border-t border-[var(--border-subtle)] pt-4 text-center text-xs">
          <Link to="/login" className="font-medium text-[var(--accent-text)] hover:underline">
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
  const [preview, setPreview] = useState<{
    workspace_name: string;
    email: string;
    role: string;
  } | null>(null);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!done) return;
    const timer = window.setTimeout(() => navigate("/login"), 1200);
    return () => window.clearTimeout(timer);
  }, [done, navigate]);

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
    setPending(true);
    try {
      await apiFetch("/invitations/accept", {
        method: "POST",
        body: JSON.stringify({ token, name, password: password || undefined }),
      });
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not accept invitation");
    } finally {
      setPending(false);
    }
  }

  return (
    <AuthLayout
      title="Workspace invitation"
      subtitle={
        preview
          ? `Join ${preview.workspace_name} as ${preview.role}`
          : "Verify the invitation token"
      }
    >
      {error && (
        <div className="mb-4">
          <AlertBanner tone="danger">{error}</AlertBanner>
        </div>
      )}
      {done ? (
        <AlertBanner tone="success">
          Invitation accepted! Redirecting to sign in...
        </AlertBanner>
      ) : (
        <form onSubmit={onSubmit} className="space-y-4">
          {preview && (
            <div className="rounded-[10px] border border-[var(--border-default)] bg-[var(--bg-inset)] px-3.5 py-2.5 text-xs text-[var(--text-muted)]">
              Invited email:{" "}
              <strong className="text-[var(--text-primary)]">{preview.email}</strong>
            </div>
          )}
          <FormField label="Full name" htmlFor="invite-name">
            <Input
              id="invite-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </FormField>
          <FormField label="Password (required for new accounts)" htmlFor="invite-password">
            <PasswordInput
              id="invite-password"
              minLength={10}
              value={password}
              onChange={setPassword}
            />
          </FormField>
          <Button type="submit" className="w-full" disabled={!token} loading={pending}>
            Accept invitation
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
